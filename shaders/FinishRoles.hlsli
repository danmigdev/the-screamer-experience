// ObjectCB g_extra.x on eligible opaque draws. CPU and pixel shaders share these
// roles. Body draws encode the measured lamp radius in the fractional part.
static const float kFinishShell = -4.0f;
static const float kFinishTyre = -5.0f;
static const float kFinishHub = -6.0f;
static const float kFinishCabin = -7.0f;
static const float kFinishWheel = -8.0f;

inline bool FinishShell(float role)
{
    return role < kFinishShell && role > kFinishShell - 0.5f;
}
