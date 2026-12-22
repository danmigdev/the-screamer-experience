// Use the same sprung-body opening for direct pixels, beam depth and ray hits.
float WheelClearance(float3 vertexPos, float3 p, float4 arch)
{
    if (!InsideHub(arch.x, arch.w, dot(vertexPos.yz, vertexPos.yz))) return -1.0;
    // Modified Rodrigues parameters keep rotations near half a turn stable.
    const float d = dot(p, p);
    const float4 q = float4(2.0 * p, 1.0 - d) / (1.0 + d);
    const float3 v = cross(q.xyz, vertexPos);
    const float3 local = vertexPos + 2.0 * (q.w * v + cross(q.xyz, v));
    const float2 yz = local.yz + arch.yz;
    return ArchClearance(yz.x, yz.y, arch.w);
}

#ifdef RT
// The TLAS contribution selects the pose of the wheel that the ray hit.
// The ray parameter is shared by the world and object-space rays.
bool WheelHit(uint contribution, float3 origin, float3 direction, float t)
{
    const uint row = 2u * (contribution - 2u);
    return WheelClearance(origin + direction * t, g_wheelRows[row].xyz, g_wheelRows[row + 1u]) >= 0.0;
}
#endif
