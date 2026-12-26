#include "S2TreeModel.h"

#include <cmath>

namespace s2trees
{
namespace
{
using V = DirectX::XMFLOAT3;
constexpr float tau = 6.2831853f;
enum Layer : uint8_t { Bark, Twig, Frond, Layers };

struct Random
{
    uint32_t state;
    float Next()
    {
        state = state * 1664525u + 1013904223u;
        return float(state >> 8) / 16777216.0f;
    }
};

// A spray grows from bottom centre to the top of a two-sided card. Keep colour
// even in the holes so linear filtering doesn't leave black fringes.
void Paint(uint8_t* pixels, Layer layer, bool snow)
{
    Random rng{139u + layer};
    const bool fir = layer == Frond;
    auto put = [&](int x, int y, int rgb, int light, uint8_t alpha)
    {
        uint8_t* p = pixels + (y * 256 + x) * 4;
        for (int c = 0; c < 3; ++c)
            p[c] = uint8_t(std::clamp(((rgb >> (16 - 8 * c)) & 255) + light, 0, 255));
        p[3] = alpha;
    };
    for (int y = 0; y < 256; ++y)
        for (int x = 0; x < 256; ++x)
        {
            if (layer == Bark)
            {
                const float grain = x + 1.5f * std::sin(y * .06f + x * .03f);
                put(x, y, 0x695447, int(12 * std::sin(grain * .52f) + 8 * std::sin(grain * 2) +
                                        25 * (rng.Next() - .5f)), 255);
            }
            else put(x, y, snow ? 0x87908e : 0x455b2e, 0, 0);
        }
    if (layer == Bark) return;

    auto stroke = [&](float x, float y, float dx, float dy, float radius, int rgb, int shade)
    {
        const int steps = int(std::max(std::abs(dx), std::abs(dy))) + 1;
        for (int k = 0; k <= steps; ++k)
        {
            const float cx = x + dx * k / steps, cy = y + dy * k / steps;
            for (int j = std::max(0, int(cy - radius)); j <= std::min(255, int(cy + radius)); ++j)
                for (int i = std::max(0, int(cx - radius)); i <= std::min(255, int(cx + radius)); ++i)
                    if ((i - cx) * (i - cx) + (j - cy) * (j - cy) <= radius * radius)
                        put(i, j, rgb, shade, 255);
        }
    };
    stroke(128, 255, 0, -235, 2, 0x604c3e, 0);
    const int shoots = snow && !fir ? 13 : 26;
    for (int i = 0; i < shoots; ++i)
    {
        const float side = i % 2 ? -1.f : 1.f;
        const float y = 244 - 198.f * i / shoots;
        const float dx = side * (70 + 27 * rng.Next()) * std::min(1.f, (y - 14) / 100);
        const float dy = -std::min(y - 22, 38 + 46 * rng.Next());
        stroke(128, y, dx, dy, 1.6f, 0x544839, 0);
        const int count = fir ? 38 : (snow ? 8 : 14);
        for (int j = 0; j < count; ++j)
        {
            const float t = (j + rng.Next()) / count;
            const float x = 128 + t * dx, h = y + t * dy;
            const float a = rng.Next() * 2.4f - .5f;
            const float u = side * std::cos(a), v = -std::sin(a);
            const int light = int(38 * rng.Next() - h * .11f);
            if (fir) stroke(x, h, u * 22, v * 20, 1.6f, 0x294938, light);
            else if (!snow) stroke(x, h, u * 13, v * 15, 4.7f, 0x53752e, light);
            else stroke(x, h, u * 20, v * 25, .95f, 0x5c5048, light);
            if (snow && rng.Next() < (fir ? .40f : .22f))
                stroke(x, h - 2, side * 9, -4, fir ? 5.f : 2.2f, 0xd4e1f1, light);
        }
    }
}

V operator+(V a, V b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
V operator*(V a, float k) { return {a.x * k, a.y * k, a.z * k}; }
V Unit(V a) { return a * (1.f / std::sqrt(a.x * a.x + a.y * a.y + a.z * a.z)); }
V Cross(V a, V b) { return {a.y*b.z - b.y*a.z, a.z*b.x - b.z*a.x, a.x*b.y - b.x*a.y}; }
V Radial(float a) { return {std::cos(a), 0, std::sin(a)}; }
constexpr V up{0, 1, 0};

struct Builder
{
    VegetationData& veg;
    std::vector<Vertex>& vertices;
    std::vector<uint32_t>& indices;
    bool snow;
    uint8_t phase = 0;

    void Point(V p, V n, float u, float v, Layer layer, float sway, int value)
    {
        const bool leaf = layer != Bark;
        const uint32_t pattern = 0x4000u | (leaf ? kPatternAtlasAlpha : kPatternAtlas);
        vertices.push_back({p, n, {u, v}, 0xff000000u | (value * 0x10101u), pattern,
                            veg.layerTexBase[layer], 0x00ff00ffu});
        const uint8_t flags = leaf ? (snow ? 9 : 1) : 0;
        veg.wind.push_back({0, uint8_t(180 * sway), phase, uint8_t(leaf && v < 1 ? 175 : 0), flags, layer, 0});
    }

    void Quad(uint32_t i)
    {
        indices.insert(indices.end(), {i, i + 1, i + 2, i + 2, i + 1, i + 3});
    }

    // Tapered limbs. Adjacent forks share both wind weight and phase at the joint.
    void Wood(V from, V to, float base, float tip, int sides, float w0, float w1)
    {
        const V axis = Unit(to + from * -1);
        const V x = Unit(Cross(axis, std::abs(axis.y) > .9f ? V{1, 0, 0} : up));
        const V z = Cross(x, axis);
        for (int i = 0; i <= sides; ++i)
        {
            const float t = float(i) / sides;
            const V n = x * std::cos(t * tau) + z * std::sin(t * tau);
            Point(from + n * base, n, 255 * t, 255, Bark, w0, 212);
            Point(to + n * tip, n, 255 * t, 0, Bark, w1, 247);
            if (i) Quad(uint32_t(vertices.size()) - 4);
        }
    }

    // Normals follow the crown instead of the card face, including on its back.
    void Spray(V from, V span, V across, V outward, Layer layer, float sway, int light)
    {
        for (int i = 0; i < 4; ++i)
        {
            const bool tip = i >= 2;
            const float side = i % 2 ? 1.f : -1.f;
            const V n = Unit(outward + across * (.28f * side) + up * (tip ? .62f : .14f));
            Point(from + span * float(tip) + across * side, n, side < 0 ? .5f : 255.5f,
                  tip ? .5f : 255.5f, layer, tip ? 1.f : sway, tip ? light : light - 42);
        }
        Quad(uint32_t(vertices.size()) - 4);
    }

    void Grow(bool fir, int variant, bool distant)
    {
        // Both LODs use the same main limbs, colours and silhouette. The near
        // mesh adds smaller forks and secondary sprays within that envelope.
        Random rng{81u + 23u * variant};
        const float height = fir ? 12.f + variant : 7.6f + .7f * variant;
        const float width = fir ? 3.6f - .65f * variant : 2.8f - .35f * variant;
        const float foot = fir ? .13f : .31f;
        const int levels = fir ? 11 : 15;
        phase = 0;
        Wood({}, up * (foot * height), .32f, .19f, distant ? 5 : 9, 0, 0);
        Wood(up * (foot * height), up * height, .19f, .025f, distant ? 5 : 8, 0, 0);
        for (int i = 0; i < levels; ++i)
        {
            const float t = float(i) / (levels - 1);
            const float y = height * (foot + (1 - foot) * t);
            const float breadth = fir ? 1 - .93f * t : std::sqrt(1 - .95f * t * t);
            const int count = fir ? 7 : 1;
            for (int k = 0; k < count; ++k)
            {
                const float a = 2.4f * i + tau * k / count + rng.Next() * .28f;
                const V d = Radial(a), side = Cross(d, up);
                const float length = width * breadth * (.82f + .28f * rng.Next());
                const V root = up * (y - .18f * rng.Next());
                const int light = 206 + int(22 * t + 26 * rng.Next());
                phase = uint8_t(rng.Next() * 255);
                if (fir)
                {
                    // Stagger tips within each whorl, keeping low boughs off the ground.
                    const float tilt = .25f + .18f * length;
                    const float rise = .72f - .3f * length - .26f * (k % 3);
                    const V span = d * length + up * std::max(rise, tilt + .2f - root.y);
                    const V across = side * (.55f * length + .13f);
                    Spray(root, span, across + up * tilt, d, Frond, 0, light);
                    Spray(root, span, across + up * -tilt, d, Frond, 0, light);
                    if (!distant)
                    {
                        Wood(root, root + span * .68f, .022f * length, .009f, 3, 0, .68f);
                        Spray(root, span * .84f + up * .22f, across, d, Frond, 0, light);
                    }
                    continue;
                }
                const V joint = root + d * (.62f * length) + up * (1.1f - .5f * t);
                Wood(root, joint, .105f - .065f * t, .043f, distant ? 3 : 5, 0, .38f);
                for (int j = -1; j <= 1; ++j)
                {
                    const V out = Radial(a + .88f * j);
                    const V end = joint + out * (.38f * length) + up * (.56f + .22f * j);
                    if (!distant) Wood(joint, end, .044f, .014f, 3, .38f, .65f);
                    const V span = out * (1.15f - .42f * t) + up * (1.58f - .25f * j);
                    const V across = Cross(out, up) * 1.15f;
                    Spray(joint, end + span + joint * -1, across, out, Twig, .38f, light);
                    if (!snow || !distant) Spray(end, span, Cross(Unit(span), across), out, Twig, .65f, light);
                    if (!snow && !distant) Spray(end, span + side * (.65f * j), across, out, Twig, .65f, light);
                }
            }
        }
    }

    void Model(bool fir, int variant)
    {
        const size_t start = vertices.size();
        VegetationPrototype p;
        p.kind = fir ? 1 : 0;
        p.lod0Start = uint32_t(indices.size());
        Grow(fir, variant, false);
        p.lod1Start = uint32_t(indices.size());
        p.lod0Count = p.lod1Start - p.lod0Start;
        Grow(fir, variant, true);
        p.lod1Count = uint32_t(indices.size()) - p.lod1Start;
        for (size_t i = start; i < vertices.size(); ++i)
            p.height = std::max(p.height, vertices[i].pos.y);
        p.centre = up * (.5f * p.height);
        for (size_t i = start; i < vertices.size(); ++i)
        {
            const V q = vertices[i].pos;
            const V r = q + p.centre * -1;
            p.radius = std::max(p.radius, std::sqrt(r.x * r.x + r.y * r.y + r.z * r.z));
            veg.wind[i - veg.vertexStart].mainBend = uint8_t(255 * std::clamp(q.y / p.height, 0.f, 1.f));
        }
        veg.prototypes.push_back(p);
    }
};
}

bool AddModels(VegetationData& veg, std::vector<Vertex>& vertices, std::vector<uint32_t>& indices,
               std::vector<uint8_t>& atlas, uint32_t& rows, bool snow)
{
    if (!veg.prototypes.empty() || !veg.instances.empty() || !veg.wind.empty() || !veg.layerTexBase.empty() ||
        rows > D3D12_REQ_TEXTURE2D_U_OR_V_DIMENSION - Layers * 256 || atlas.size() != size_t(rows) * 256 * 4)
        return false;
    veg.layerSize = 256;
    atlas.resize(size_t(rows + Layers * 256) * 256 * 4);
    for (Layer layer : {Bark, Twig, Frond})
    {
        veg.layerTexBase.push_back(rows * 256);
        Paint(atlas.data() + size_t(rows) * 256 * 4, layer, snow);
        rows += 256;
    }
    veg.vertexStart = uint32_t(vertices.size());
    Builder b{veg, vertices, indices, snow};
    for (bool fir : {false, true})
        for (int variant = 0; variant < 2; ++variant)
            b.Model(fir, variant);
    veg.vertexCount = uint32_t(vertices.size()) - veg.vertexStart;
    return true;
}
}
