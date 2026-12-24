#include "RenderFallback.h"

#include <cassert>
#include <cstdio>
#include <cstring>

int main()
{
    const auto normal = RenderFallback::Detect(false, true, false, true, false);
    assert(!normal.lighting && !normal.upscaling);
    const auto raster = RenderFallback::Detect(false, false, false, true, false);
    assert(std::strstr(raster.lighting, "unavailable") && !raster.upscaling);
    const auto unavailable = RenderFallback::Detect(false, true, false, false, true);
    assert(!unavailable.lighting && std::strstr(unavailable.upscaling, "DLSS and DLAA unavailable"));
    const auto native = RenderFallback::Detect(false, true, false, true, true);
    assert(!native.lighting && std::strstr(native.upscaling, "failed"));
    const auto forced = RenderFallback::Detect(true, false, true, false, true);
    assert(std::strstr(forced.lighting, "disabled") && std::strstr(forced.upscaling, "Streamline disabled"));
    const auto both = RenderFallback::Detect(false, false, false, false, false);
    assert(std::strstr(both.lighting, "Raster") && std::strstr(both.upscaling, "Native"));
    std::puts("Rendering fallback notices passed");
    return 0;
}
