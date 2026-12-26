// ObjectCB g_extra.x on eligible opaque draws. CPU and pixel shaders share these
// roles. Body draws encode the measured lamp radius in the fractional part.
static const float kFinishShell = -4.0f;
static const float kFinishTyre = -5.0f;
static const float kFinishHub = -6.0f;
static const float kFinishCabin = -7.0f;
static const float kFinishWheel = -8.0f;
static const float kArchWheel = -9.0f;
static const float kFinishSleeve = -10.0f;
// Local S2 interior only. The opaque body uses extra.y for the front
// windscreen seam. Flat cabin trim carries its material tag in texBase.
static const float kS2Bonnet = -11.0f;
static const unsigned int kS2InteriorTag = 0x53324342u;
// PSGlass only, in g_surface.x. Wiper information stays in g_extra.
static const float kFinishInnerGlass = -1.0f;
static const float kS2InnerGlass = -2.0f;

inline bool FinishInterior(float role)
{
    return role == kFinishCabin || role == kFinishWheel || role == kFinishSleeve;
}

static const int kArchSlots = 10 * 8; // ten cars, each with four tyres and four spinning hubs

// The fractional part on a spinning alpha plane limits its black border
// to the shoulder of the paired tyre, independent of spin and filtering.
inline bool ArchWheel(float role)
{
    return role <= kArchWheel && role > kFinishSleeve;
}

inline bool InsideHub(float role, float radius, float distanceSquared)
{
    const float limit = (kArchWheel - role) * radius;
    return role == kArchWheel || distanceSquared <= limit * limit;
}

// Draw-only return behind the top of the wheelhouse. Keep the tread below
// the crown intact even at full lock. The 80 mm bump stroke has 40 mm of
// headroom for the original off-centre wheel art and the sprung body's tilt.
inline float ArchClearance(float y, float z, float radius)
{
    const float headroom = 0.08f + 0.04f;
    const float drop = z * z / (2.0f * (radius + 0.08f));
    return radius + (drop < headroom ? headroom - drop : 0.0f) - y;
}

inline bool FinishShell(float role)
{
    return role < kFinishShell && role > kFinishShell - 0.5f;
}
