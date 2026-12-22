#pragma once

#include "CarFinish.h"
#include "TyreSupport.h"
#include <DirectXMath.h>
#include <algorithm>
#include <cmath>

namespace wheelArch
{
// Only the blended front return has been qualified for this presentation.
// Check the original owner before any race grid substitutions.
inline bool FlushFront(unsigned owner, float revision)
{
    return owner == 0 && (revision == -15.0f || revision == -16.0f);
}

constexpr float kFrontShift = .225f; // fraction of the generated tyre radius

// The shifted outer edge can reach an adjacent road triangle on a bank.
// Check the bottom first, then both sides of the contact patch at the
// trace's angular spacing and at the rounded tread's second ring.
inline float TreadLift(const CollisionWorld& road, const DirectX::XMFLOAT4X4& physical,
                       const DirectX::XMFLOAT3& delta, float edge, float radius)
{
    using namespace DirectX;
    static const XMFLOAT2 arc[] = {
        {-1, 0},
        {-std::cos(XM_PI / 24),  std::sin(XM_PI / 24)}, {-std::cos(XM_PI / 24), -std::sin(XM_PI / 24)},
        {-std::cos(XM_PI / 16),  std::sin(XM_PI / 16)}, {-std::cos(XM_PI / 16), -std::sin(XM_PI / 16)}
    };
    XMMATRIX wheel = XMLoadFloat4x4(&physical);
    wheel.r[3] += XMLoadFloat3(&delta);
    const float ref = XMVectorGetY(wheel.r[3]) - radius;
    float reach = 0, depth = 0;
    for (const XMFLOAT2& p : arc)
    {
        const XMVECTOR q = XMVector3TransformCoord(XMVectorSet(edge, radius * p.x, radius * p.y, 1), wheel);
        float height;
        if (road.SurfaceHeight(XMVectorGetX(q), XMVectorGetZ(q), ref, height))
        {
            const float contact = height - XMVectorGetY(q);
            // Fade away from the support plane. Ignore gaps and unrelated layers.
            const float weight = std::clamp(2.0f - std::fabs(contact) / (.05f * radius), 0.0f, 1.0f);
            if (p.y == 0) reach = weight;
            depth = std::max(depth, weight * std::clamp(contact - .0018f, 0.0f, .0035f));
        }
        if (reach == 0) return 0;
    }
    // Leave room for tyre compression. Bound the adjustment independently
    // of frame time so cuts, replay seeks and ghosts use the same height.
    return reach * depth;
}

// The two front assemblies follow the unsprung axle. The body tilts on
// its springs, so retract the loaded side as its available clearance falls.
// The rear tyre has no spin or steering: its X axis gives a stable lateral
// direction even in a banked turn or a recorded ghost.
template<class Draw, class Model>
void Present(Draw* body, const Model& model, bool cut, const CollisionWorld& road)
{
    if (!model.flushFront || !model.contactShell.indexCount) return;
    using namespace DirectX;
    const auto& wheels = model.wheels;
    size_t rear = 0;
    while (rear < wheels.size() && (wheels[rear].front || wheels[rear].spins || wheels[rear].smoke)) ++rear;
    if (rear == wheels.size()) return;
    const XMVECTOR axle = XMLoadFloat4x4(&body[1 + rear].world).r[0];
    const XMMATRIX shell = XMLoadFloat4x4(&body->world);
    for (size_t t = 0; t < wheels.size(); ++t)
    {
        const auto& tyre = wheels[t];
        if (!tyre.front || tyre.spins || tyre.smoke || !(tyre.radius > 0) || tyre.offset.x == 0) continue;
        const float side = tyre.offset.x > 0 ? 1.0f : -1.0f;
        const XMVECTOR centre = XMLoadFloat4x4(&body[1 + t].world).r[3];
        const float dy = XMVectorGetX(XMVector3Dot(centre - shell.r[3], shell.r[1])) - tyre.offset.y;
        const float travel = std::clamp(std::max(dy / .08f, -dy / .12f), 0.0f, 1.0f);
        const float roll = std::max(0.0f, side * XMVectorGetX(XMVector3Dot(axle, shell.r[1])));
        float shift = tyre.radius * std::max(0.0f, kFrontShift - roll * (.40f + travel * travel));
        const float edge = tyre.treadCentre + side * .5f * tyre.treadWidth;
        if (tyre.treadWidth > 0)
        {
            // Reserve room for the turned tread inside the existing footprint.
            // Use the unsprung axes on a bank and the same rim allowance as CarBox.
            const XMMATRIX pose = XMLoadFloat4x4(&body[1 + t].world);
            const float cs = std::fabs(XMVectorGetX(XMVector3Dot(axle, pose.r[0])));
            const float sn = std::fabs(XMVectorGetX(XMVector3Dot(axle, pose.r[2])));
            constexpr float rimLip = .01f;
            const float extent = (side * edge + rimLip) * cs + tyre.radius * sn;
            const float room = model.halfW - side * (tyre.offset.x - model.boxX) - extent;
            shift = std::min(shift, std::max(0.0f, room));
        }
        for (size_t h = 0; h < wheels.size(); ++h)
        {
            const auto& hub = wheels[h];
            if (!hub.front || !hub.spins || hub.smoke || hub.offset.x != tyre.offset.x ||
                hub.offset.y != tyre.offset.y || hub.offset.z != tyre.offset.z) continue;
            XMFLOAT3 delta;
            XMStoreFloat3(&delta, XMVectorScale(axle, side * shift));
            if (shift > 0 && tyre.treadWidth > 0)
                delta.y += TreadLift(road, body[1 + t].world, delta, edge, tyre.radius);
            body[1 + h].wheelShift = body[1 + t].wheelShift = delta;
            if (cut) body[1 + h].prevWheelShift = body[1 + t].prevWheelShift = delta;
            break;
        }
    }
}

// The outer shoulder can cross a narrow kerb between the five probes,
// even when the unshifted tread clears it. Keep the largest tested
// fraction of the existing shift that adds no overlap at the contact.
template<class Corner>
void Retract(DrawItem* body, const Corner& corner, bool cut, const CollisionWorld& road)
{
    if (corner.hub < 0 || corner.tyre < 0) return;
    DrawItem& tyre = body[1 + corner.tyre];
    DrawItem& hub = body[1 + corner.hub];
    const auto full = DirectX::XMLoadFloat3(&tyre.wheelShift);
    if (DirectX::XMVector3Equal(full, DirectX::XMVectorZero())) return;
    auto depth = [&](const DirectX::XMFLOAT4X4& pose) {
        return road.TreadOverlap(pose, corner.tread, corner.x0, corner.x1, corner.radius,
                                 .0015f, suspension::kKerbRise);
    };
    const float shifted = depth(tyre.DisplayWorld());
    if (shifted <= 0) return;
    const float base = depth(tyre.world);
    if (shifted <= base) return;
    float safe = 0.f, outside = 1.f;
    // Seven halvings give sub-millimetre resolution for a car tyre.
    for (int i = 0; i < 7; ++i)
    {
        const float f = .5f * (safe + outside);
        DirectX::XMStoreFloat3(&tyre.wheelShift, DirectX::XMVectorScale(full, f));
        if (depth(tyre.DisplayWorld()) <= base) safe = f;
        else outside = f;
    }
    DirectX::XMStoreFloat3(&tyre.wheelShift, DirectX::XMVectorScale(full, safe));
    hub.wheelShift = tyre.wheelShift;
    if (cut) tyre.prevWheelShift = hub.prevWheelShift = tyre.wheelShift;
}

// A ray can hit another car's wheel. Inline queries reserve hit-group
// contributions 0 for ordinary geometry and 1 for transmitting car glass.
struct Table
{
    struct Pose { DirectX::XMFLOAT4 rotation, arch; };
    Pose wheel[carFinish::kArchSlots];

    template<class Draw>
    unsigned Capture(const Draw& draw, unsigned& used)
    {
        if (!carFinish::ArchWheel(draw.extra.x) || used >= carFinish::kArchSlots) return 0;
        wheel[used] = {draw.cabin, draw.extra};
        return 2u + used++;
    }
};
static_assert(sizeof(Table) == carFinish::kArchSlots * 32, "Per-wheel constants must match FrameCB");

// The original steering pivot can sit close to one sidewall. In a hard
// turn the tread can reach through the visual arch as the body rolls.
// Encode the opening in wheel space without moving either draw.
template<class Draw, class Model, class Wheel>
void Apply(Draw& draw, const DirectX::XMFLOAT4X4& body, const Model& model, const Wheel& wheel)
{
    if (!model.finishCandidate || model.reconstructed || !model.contactShell.indexCount ||
        wheel.smoke || !(wheel.radius > 0.0f)) return;
    using namespace DirectX;
    const XMMATRIX b = XMLoadFloat4x4(&body);
    const XMFLOAT4X4 pose = draw.DisplayWorld();
    const XMMATRIX w = XMLoadFloat4x4(&pose);
    const XMMATRIX inverse = XMMatrixTranspose(b);
    const XMVECTOR delta = XMVector3TransformNormal(w.r[3] - b.r[3], inverse) - XMLoadFloat3(&wheel.offset);
    XMVECTOR q = XMQuaternionNormalize(XMQuaternionRotationMatrix(w * inverse));
    if (XMVectorGetW(q) < 0.0f) q = XMVectorNegate(q);
    const XMVECTOR p = XMVectorScale(q, 1.0f / (1.0f + XMVectorGetW(q)));
    XMStoreFloat4(&draw.cabin, XMVectorSetW(p, 0.0f));
    draw.extra = XMFLOAT4(carFinish::kArchWheel, XMVectorGetY(delta), XMVectorGetZ(delta), wheel.radius);
}

// An original spinning alpha plane includes a flat black border that
// extends beyond the rounded rubber. Keep the rim and half the shoulder.
inline float HubLimit(const std::vector<DirectX::XMFLOAT3>& tread, float edge, float radius,
                      const MeshRange& mesh, const std::vector<Vertex>& vertices,
                      const std::vector<uint32_t>& indices)
{
    const size_t end = size_t(mesh.indexStart) + mesh.indexCount;
    if (!(radius > 0) || !mesh.indexCount || end > indices.size()) return 0;
    const float x = vertices[indices[mesh.indexStart]].pos.x;
    if (std::fabs(x - edge) > .05f * radius) return 0;
    for (size_t i = mesh.indexStart; i < end; ++i)
    {
        const auto& v = vertices[indices[i]];
        if ((v.pattern & 255u) != kPatternAtlasAlpha || std::fabs(v.pos.x - x) > .0001f) return 0;
    }
    float sidewall = 0;
    for (const auto& v : tread)
        if (std::fabs(v.x - edge) <= .0001f)
            sidewall = std::max(sidewall, std::sqrt(v.y * v.y + v.z * v.z));
    if (!(sidewall > 0 && sidewall < radius - .0001f)) return 0;
    const float limit = .5f * (1 + sidewall / radius);
    return carFinish::ArchWheel(carFinish::kArchWheel - limit) ? limit : 0;
}

// The loaded tyre can already be at its stop. Measure the support it
// needs before deciding which portion the spring alone can take up.
template<class Model, class Corner>
float RoadLift(const DrawItem* body, const Model& model, const Corner& corner, float travel,
               const CollisionWorld& road)
{
    if (model.reconstructed || !model.finishCandidate || !model.contactShell.indexCount ||
        corner.tyre < 0 || corner.hub < 0 || travel <= -suspension::kDroop + .0001f) return 0;
    const DrawItem& tyre = body[1 + corner.tyre];
    if (!tyre.mesh.indexCount || !body[1 + corner.hub].mesh.indexCount) return 0;
    // Leave a millimetre of contact for floating-point error on a bank.
    return road.TreadOverlap(tyre.world, corner.tread, corner.x0, corner.x1, corner.radius, .001f, 0,
                             corner.hubLimit > 0 ? &corner.bottom : nullptr);
}

// Both springs on an axle share the rise of the body. The other wheel
// may already be at full extension. Never pull it away from its support.
inline float AxleRise(float left, float right, float liftL, float liftR)
{
    // Fit the loaded axle first. Extra extension can only use the travel left over.
    const float a = left + std::max(0.f, liftL), b = right + std::max(0.f, liftR);
    const float need = std::max(a, b) - suspension::kBump;
    if (need <= .0001f || (liftL <= 0 && liftR <= 0)) return 0;
    return std::max(0.f, std::min(need, std::min(a, b) + suspension::kDroop));
}

// The hubs on a single axle can be staggered. Fit the body plane to
// the two axle midpoints and check each pivot against full extension.
inline bool FitAxles(const float z[4], float travel[4], const float lift[4],
                     float& front, float& rear, float& riseF, float& riseR)
{
    front = .5f * (z[0] + z[1]);
    rear = .5f * (z[2] + z[3]);
    if (std::fabs(front - rear) <= .001f) return false;
    riseF = AxleRise(travel[0], travel[1], lift[0], lift[1]);
    riseR = AxleRise(travel[2], travel[3], lift[2], lift[3]);
    if (riseF <= 0 && riseR <= 0) return false;
    const float slope = (riseR - riseF) / (rear - front);
    float fitted[4];
    for (int i = 0; i < 4; ++i)
    {
        fitted[i] = travel[i] - (riseF + slope * (z[i] - front));
        if (fitted[i] + std::max(0.f, lift[i]) < -suspension::kDroop - .0001f) return false;
    }
    for (int i = 0; i < 4; ++i) travel[i] = fitted[i];
    return true;
}

// Rotate the shell as a rigid unit about the chassis axle. The front
// and rear heights are specified along the chassis up axis, in metres.
inline void RaiseShell(DirectX::XMFLOAT4X4& shell, const DirectX::XMFLOAT3& origin,
                       const DirectX::XMFLOAT3& right, const DirectX::XMFLOAT3& up,
                       float frontZ, float rearZ, float front, float rear)
{
    using namespace DirectX;
    const float slope = (rear - front) / (rearZ - frontZ);
    const float heave = front - frontZ * slope;
    XMMATRIX m = XMLoadFloat4x4(&shell);
    const XMVECTOR pivot = XMLoadFloat3(&origin);
    m.r[3] -= pivot;
    m *= XMMatrixRotationAxis(XMLoadFloat3(&right), -std::atan(slope));
    m.r[3] += pivot + XMVectorScale(XMLoadFloat3(&up), heave);
    XMStoreFloat4x4(&shell, m);
}

// Keep the physical pivot and the previous frame intact. Both parts use
// the same displacement, including when a camera cut resets their history.
template<class Model, class Corner>
void FitRoad(DrawItem* body, const Model& model, const Corner& corner, float travel, float request, bool cut)
{
    if (model.reconstructed || !model.finishCandidate || !model.contactShell.indexCount ||
        corner.tyre < 0 || corner.hub < 0) return;
    DrawItem& tyre = body[1 + corner.tyre];
    DrawItem& hub = body[1 + corner.hub];
    DirectX::XMFLOAT3 delta{};
    if (request != 0)
    {
        const auto& w = tyre.world;
        const float lift = std::clamp(request, std::min(0.f, -suspension::kDroop - travel),
                                      std::max(0.f, suspension::kBump - travel));
        delta = {w._21 * lift, w._22 * lift, w._23 * lift};
    }
    tyre.wheelShift = hub.wheelShift = delta;
    if (cut) tyre.prevWheelShift = hub.prevWheelShift = delta;
    Apply(tyre, body->world, model, model.wheels[corner.tyre]);
    Apply(hub, body->world, model, model.wheels[corner.hub]);
    if (hub.extra.x == carFinish::kArchWheel) hub.extra.x -= corner.hubLimit;
}
}
