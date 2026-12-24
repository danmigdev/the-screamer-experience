#pragma once

// Keep the preference in settings. These notices describe what this session can actually draw.
struct RenderFallback
{
    const char* lighting = nullptr;
    const char* upscaling = nullptr;

    static RenderFallback Detect(bool forceRaster, bool supportsDxr, bool noStreamline, bool dlssAvailable, bool modeFailed)
    {
        RenderFallback status;
        if (forceRaster) status.lighting = "Raster lighting (ray tracing disabled)";
        else if (!supportsDxr) status.lighting = "Raster lighting (ray tracing unavailable)";

        if (noStreamline) status.upscaling = "Native resolution (Streamline disabled)";
        else if (!dlssAvailable) status.upscaling = "Native resolution (DLSS and DLAA unavailable)";
        else if (modeFailed) status.upscaling = "Native resolution (DLSS or DLAA failed)";
        return status;
    }
};
