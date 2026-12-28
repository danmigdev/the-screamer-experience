#pragma once

#include "CollisionWorld.h"
#include "Contacts.h"

// Contact solver for cars: car vs car (oriented footprints, SAT) and car vs the track's walls
// (CollisionWorld), with an impulse response on planar rigid bodies (mass, yaw inertia,
// restitution, Coulomb friction) and position correction split by inverse mass.
//
// It is independent of how a car is driven: the caller fills one CarBody per car from its own
// state (pose, velocity, yaw rate), calls ResolveContacts once per (sub)step, and maps the
// outputs (push, dVel, dYawRate) back to its state. AI cars on racing lines (ScreamerScene)
// and an input-driven car can share it.
struct CarBody
{
    CollisionWorld::Box box;     // pose and footprint (base = footprint centre on the road)
    float mass = 1200.0f;        // kg
    float inertia = 2200.0f;     // yaw moment of inertia (kg m^2)
    DirectX::XMFLOAT2 vel = {};  // horizontal velocity (x, z) of the footprint centre, m/s
    float yawRate = 0.0f;        // rad/s, + = nose turning right (clockwise seen from above)
    bool active = true;          // false: ignored (not on the track)
    bool walls = true;           // false: no wall contacts (a course car outside the loaded legs)
    // Driven by a model that answers its own contacts (the classic S1 car): other cars give way to
    // it entirely and the walls push it back, position only (no impulse, no friction, no events);
    // it yields to another car only by what that car could not give (pinned against a wall).
    bool obstacle = false;

    // Outputs of the last ResolveContacts. box.base, vel and yawRate are also updated in place.
    enum Source : uint8_t { WallPush = 1, CarPush = 2, Impulse = 4 };
    uint8_t sources = 0; // Keep the sources even when opposing corrections cancel.
    DirectX::XMFLOAT2 push = {}; // position correction (x, z), m
    DirectX::XMFLOAT2 dVel = {}; // velocity change (x, z), m/s
    float dYawRate = 0.0f;       // rad/s
};

// A fixed step can include several collision substeps and silent pose corrections.
struct StepContactSources
{
    uint8_t bits = 0;
    void Include(const CarBody& body) { bits |= body.sources; }
    bool WallOnly() const { return bits == CarBody::WallPush; }
    // With no impulse the ordinary solver retains the incoming motion.
    // Settling zeroes velocities only in its temporary copy.
    bool Stationary(const CarBody& body) const
    {
        return !(bits & CarBody::Impulse) && body.vel.x == 0 && body.vel.y == 0 && body.yawRate == 0;
    }
    // Both corrections must have occurred in the ordinary solver, not just while settling.
    bool StationaryWallAndCar(const CarBody& body) const
    {
        return body.active && !body.obstacle && Stationary(body) &&
               bits == (CarBody::WallPush | CarBody::CarPush) && body.sources == bits;
    }
};

struct ContactParams
{
    float restitutionCar = 0.25f;  // car-car bounce
    float restitutionWall = 0.2f;  // car-wall bounce
    float frictionCar = 0.3f;      // Coulomb friction between bodies
    float frictionWall = 0.35f;    // scraping along walls and barriers
    float impactSpeed = 2.0f;      // closing speed (m/s) above which a contact is an impact (else scraping)
    float maxStepHeight = 1.0f;    // cars whose bases differ more than this along up never touch
    int iterations = 4;            // position-correction passes
};

// Distance between two footprints along their best separating axis (m); < 0: they overlap by
// that much.
float FootprintGap(const CollisionWorld::Box& a, const CollisionWorld::Box& b);
// The same with that axis (unit, x / z), pointing from b towards a.
float FootprintGap(const CollisionWorld::Box& a, const CollisionWorld::Box& b, DirectX::XMFLOAT2& axis);
// Contact point for already overlapping footprints, as used by the impulse solver.
DirectX::XMFLOAT3 FootprintContact(const CollisionWorld::Box& a, const CollisionWorld::Box& b);

// Resolves all contacts of one simulation (sub)step. Appends one ContactEvent per car per
// contact (car-car contacts produce one event for each car, normal towards that car).
void ResolveContacts(const CollisionWorld& world, std::vector<CarBody>& cars, const ContactParams& params,
                     std::vector<ContactEvent>& events);
