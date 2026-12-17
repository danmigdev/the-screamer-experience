#include "PostFx.h"

#include <cstdio>

// Evaluate the integer texel addresses sent to PSPicture, with an asymmetric synthetic image.
static bool CheckMapping(const PostFx& fx, int width, int height)
{
    const auto map = fx.PicturePixels(width, height);
    for (int y = 0; y < height; ++y)
        for (int x = 0; x < width; ++x)
        {
            const int sx = map.origin[0] + map.step[0] * x;
            const int sy = map.origin[1] + map.step[1] * y;
            if (sx < 0 || sx >= width || sy < 0 || sy >= height) return false;
            const int wantedRow = fx.flipVertical ? height - 1 - y : y;
            const int wantedColumn = fx.flipHorizontal ? width - 1 - x : x;
            if (sy * width + sx != wantedRow * width + wantedColumn) return false;
        }
    return true;
}

int main()
{
    PostFx fx;
    if (fx.flipHorizontal || fx.flipVertical) return 1;
    for (bool enabled : {false, true})
        for (bool horizontal : {false, true})
            for (bool vertical : {false, true})
            {
                fx.settings.enabled = enabled;
                fx.flipHorizontal = horizontal;
                fx.flipVertical = vertical;
                if (!CheckMapping(fx, 1, 1) || !CheckMapping(fx, 4, 3) || !CheckMapping(fx, 7, 6) ||
                    !CheckMapping(fx, 17, 9))
                    return 1;
            }
    std::puts("Race picture orientation passed all 32 cases");
    return 0;
}
