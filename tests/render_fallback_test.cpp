#include "RenderFallback.h"

#include <cassert>
#include <cstdio>
#include <cstring>
#include <initializer_list>

int main()
{
    using Lighting = RenderFallback::Lighting;
    for (bool allowed : {false, true})
    {
        assert(RenderFallback::ChooseLighting(false, true, false, allowed) == Lighting::RayTracing);
        assert(RenderFallback::ChooseLighting(false, false, true, allowed) == Lighting::Unavailable);
        assert(RenderFallback::ChooseLighting(true, true, true, allowed) == Lighting::Disabled);
    }
    assert(RenderFallback::ChooseLighting(false, true, true, true) == Lighting::RayTracing);
    const auto shared = RenderFallback::ChooseLighting(false, true, true, false);
    assert(shared == Lighting::SharedMemory);
    assert(RenderFallback::LimitLampGroups(true, true, false));
    assert(!RenderFallback::LimitLampGroups(true, true, true));
    assert(!RenderFallback::LimitLampGroups(false, true, false));
    assert(!RenderFallback::LimitLampGroups(true, false, false));
    const auto low = RenderFallback::Detect(shared, true, false, false);
    assert(std::strstr(low.lighting, "shared memory") && std::strstr(low.upscaling, "Streamline disabled"));
    const auto normal = RenderFallback::Detect(Lighting::RayTracing, false, true, false);
    assert(!normal.lighting && !normal.upscaling);
    const auto raster = RenderFallback::Detect(Lighting::Unavailable, false, true, false);
    assert(std::strstr(raster.lighting, "unavailable") && !raster.upscaling);
    const auto unavailable = RenderFallback::Detect(Lighting::RayTracing, false, false, true);
    assert(!unavailable.lighting && std::strstr(unavailable.upscaling, "DLSS and DLAA unavailable"));
    const auto native = RenderFallback::Detect(Lighting::RayTracing, false, true, true);
    assert(!native.lighting && std::strstr(native.upscaling, "failed"));
    const auto forced = RenderFallback::Detect(Lighting::Disabled, true, false, true);
    assert(std::strstr(forced.lighting, "disabled") && std::strstr(forced.upscaling, "Streamline disabled"));
    const auto both = RenderFallback::Detect(Lighting::Unavailable, false, false, false);
    assert(std::strstr(both.lighting, "Raster") && std::strstr(both.upscaling, "Native"));
    std::puts("Rendering fallback notices passed");
    return 0;
}
