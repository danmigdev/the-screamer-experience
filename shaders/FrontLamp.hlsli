// Shared by BuildLocalLights and LocalLights. A shadow ray starts just
// beyond the painted cover. Emission stays centred on the cover itself.
static const float kBeamLead = 0.15f;
static const int kLightLensFlag = 2;
static const int kLightGlassFlag = 4;

inline float FrontRamp(float low, float high, float value)
{
    float t = (value - low) / (high - low);
    t = t < 0.0f ? 0.0f : (t > 1.0f ? 1.0f : t);
    return t * t * (3.0f - 2.0f * t);
}

inline float FrontLampMask(float radius, float distanceToPanel, float darkest, float brightest, bool glass)
{
    const float falloff = 1.0f - FrontRamp(0.52f * radius, radius, distanceToPanel);
    if (!glass) return falloff * FrontRamp(0.47f, 0.81f, darkest);
    // Frosted glass has darker texels. Keep coloured indicators unlit.
    const float neutral = 1.0f - FrontRamp(0.12f, 0.28f, brightest - darkest);
    return falloff * neutral * FrontRamp(0.23f, 0.36f, darkest) * 2.45f;
}
