// Output transform of the final image: scene-linear colour -> back buffer (R8G8B8A8_UNORM).
// One place for the plain blit (Blit.hlsl) and the post-processing composite (PostFx.hlsl), so
// both paths keep the same look. An exposure or tone curve (feat/lighting-tuning) goes here.

float3 DisplayTransform(float3 c)
{
    return saturate(c);
}
