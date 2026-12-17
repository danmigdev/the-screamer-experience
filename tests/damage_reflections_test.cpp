#include "Damage.h"

#include <cassert>
#include <cstdio>

namespace
{
bool Same(MeshRange a, MeshRange b)
{
    return a.indexStart == b.indexStart && a.indexCount == b.indexCount;
}
}

int main()
{
    // Two separate panels and a lamp overlay. Tessellation changes the
    // index counts, so the trace ranges must follow the final draws.
    std::vector<Vertex> vertices(6);
    vertices[0].pos = {-1, 0, 0};
    vertices[1].pos = {1, 0, 0};
    vertices[2].pos = {0, 1, 0};
    vertices[3].pos = {-1, 1, 0};
    vertices[4].pos = {1, 1, 0};
    vertices[5].pos = {0, 2, 1};
    for (size_t i = 0; i < vertices.size(); ++i)
    {
        vertices[i].normal = {0, 0, 1};
        vertices[i].pattern = i < 3 ? 0u : 0x8000u;
    }
    std::vector<uint32_t> indices = {0, 1, 2, 3, 4, 5, 0, 1, 2};
    std::vector<DamageModelDesc> models(2);
    models[0].body = {0, 3};
    models[0].glass = {3, 3};
    models[0].lamps = {6, 3};
    models[1].body = {0, 3};
    CarDamage damage;
    damage.Prepare(vertices, indices, models, {}, 0, 0);
    damage.SetCars(3);
    const auto& instances = damage.Deformations().instances;
    assert(instances.size() == 3);
    assert(models[0].body.indexCount > 3 && models[0].glass.indexCount > 3);
    assert(models[0].lamps.indexCount > 0);
    assert(instances[0].offset != instances[2].offset);
    for (size_t i = 0; i < instances.size(); ++i)
    {
        const auto& draws = models[i % models.size()];
        const auto& instance = instances[i];
        assert(Same(instance.RayMesh(false), draws.body));
        assert(Same(instance.RayMesh(true), draws.glass));
        for (const MeshRange mesh : {instance.RayMesh(false), instance.RayMesh(true)})
        {
            if (mesh.indexCount == 0) continue;
            assert(!Same(mesh, draws.lamps));
            for (uint32_t j = 0; j < mesh.indexCount; ++j)
            {
                const uint32_t v = indices.at(mesh.indexStart + j);
                assert(v >= instance.firstVertex && v - instance.firstVertex < instance.vertexCount);
            }
        }
    }
    assert(instances[1].RayMesh(true).indexCount == 0);
    std::puts("Damage reflection ranges passed");
    return 0;
}
