// Shared by PSMain and the CPU light position estimate in ScreamerScene.
// Both inputs are the original panel texels, with gb = max(green, blue).
inline float RearRamp(float low, float high, float value)
{
    float t = (value - low) / (high - low);
    t = t < 0.0f ? 0.0f : (t > 1.0f ? 1.0f : t);
    return t * t * (3.0f - 2.0f * t);
}

inline float RearLampMask(float r, float gb, float offR, float offGB, float lamp, float thrust)
{
    // Keep bright cores which gain red, rejecting unchanged paint and weak spill.
    const float core = RearRamp(0.72f, 0.82f, r) * RearRamp(0.15f, 0.23f, r - offR);
    // A lens is red in both frames. A white-hot exhaust can share the panel.
    if (r - gb > 0.09f) return lamp * core * RearRamp(0.05f, 0.15f, offR - offGB);
    return thrust * core;
}
