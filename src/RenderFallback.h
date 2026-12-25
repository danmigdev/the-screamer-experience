#pragma once

// Keep the preference in settings. These notices describe what this session can actually draw.
struct RenderFallback
{
    const char* lighting = nullptr;
    const char* upscaling = nullptr;

    enum class Lighting { RayTracing, Disabled, Unavailable, SharedMemory };

    static Lighting ChooseLighting(bool forceRaster, bool supportsDxr, bool uma, bool allowUmaDxr)
    {
        if (forceRaster) return Lighting::Disabled;
        if (!supportsDxr) return Lighting::Unavailable;
        if (uma && !allowUmaDxr) return Lighting::SharedMemory;
        return Lighting::RayTracing;
    }

    // Keep the existing distance ranking and fade. Limit how many groups
    // illuminate surfaces and mist on the shared-memory Low preset.
    static bool LimitLampGroups(bool sharedMemory, bool lowEffects, bool customCount)
    {
        return sharedMemory && lowEffects && !customCount;
    }

    static RenderFallback Detect(Lighting path, bool noStreamline, bool dlssAvailable, bool modeFailed)
    {
        RenderFallback status;
        if (path == Lighting::Disabled) status.lighting = "Raster lighting (ray tracing disabled)";
        else if (path == Lighting::Unavailable) status.lighting = "Raster lighting (ray tracing unavailable)";
        else if (path == Lighting::SharedMemory) status.lighting = "Raster lighting (shared memory GPU)";

        if (noStreamline) status.upscaling = "Native resolution (Streamline disabled)";
        else if (!dlssAvailable) status.upscaling = "Native resolution (DLSS and DLAA unavailable)";
        else if (modeFailed) status.upscaling = "Native resolution (DLSS or DLAA failed)";
        return status;
    }
};
