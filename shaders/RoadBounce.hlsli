// The road fills shadowed side panels and wheels. Fade out at the contact
// patch and towards the roof. Already lit paint keeps its direct lighting.
inline float RoadBounceWeight(float height, float normalY, float albedo, float lit)
{
    if (height <= 0.0f || normalY >= 1.0f || albedo <= 0.0f || lit >= 0.55f * albedo) return 0.0f;
    float shade = (0.55f * albedo - lit) / (0.42f * albedo);
    float contact = height * 5.0f;
    float facing = 1.0f - normalY;
    return (shade < 1.0f ? shade : 1.0f) * (contact < 1.0f ? contact : 1.0f) *
           (facing < 1.0f ? facing : 1.0f) / (1.0f + 0.5f * height * height);
}
