#pragma once

#include "ClassicDriving.h"

// A difficulty row belongs to a place among the rivals, independent of body,
// paint and starting position of the player. A single row applies to all.
class S1RivalPace
{
public:
    using Driver = ClassicDriveData::Driver;

    // The optional remaster step raises each rival's target while keeping the original
    // acceleration, braking, passing and marker rules. Never change the source rows.
    static constexpr float kOverdriveSpeed = 1.035f;

    bool Configure(const ClassicDriveData& data, size_t file, size_t cars, size_t player, bool overdrive = false)
    {
        if (cars < 2 || player >= cars || file >= data.opponents.size() || data.zones.empty()) return false;
        const auto& rows = data.opponents[file].drivers;
        if (rows.size() != 1 && rows.size() < cars - 1) return false;
        drivers_.clear();
        markers_ = data.zones;
        for (size_t i = 0; i < cars; ++i)
        {
            // The unfilmed last car in an attract run also needs a driver.
            const size_t row = i == player || rows.size() == 1 ? 0 : i - size_t(i > player);
            drivers_.push_back(rows[row]);
            if (overdrive && i != player) drivers_.back().maxSpeed *= kOverdriveSpeed;
        }
        return true;
    }

    const Driver* At(size_t slot) const { return slot < drivers_.size() ? &drivers_[slot] : nullptr; }

    // Only the next marker along this lap can advance a racing line. Project
    // onto the line itself so an avoidance manoeuvre cannot skip a marker.
    float Target(const Driver& driver, size_t& marker, float x, float z, bool behind = false) const
    {
        const size_t next = (marker + 1) % markers_.size();
        const auto& zone = markers_[next];
        const float dx = zone.x - x, dz = zone.z - z;
        if (dx * dx + dz * dz <= zone.radius * zone.radius) marker = next;
        // Fit to the two measured pursuit speeds. This changes the limit,
        // never the velocity directly. A pass removes the allowance.
        constexpr float pursuit = 4.0f / 3.0f;
        const float top = driver.maxSpeed + (behind ? pursuit * driver.skill : 0.0f);
        // The marker can raise the target above normal pace. The driver
        // still accelerates and brakes at its own rates across the boundary.
        return top * markers_[marker].pace;
    }

private:
    std::vector<Driver> drivers_;
    std::vector<ClassicZone> markers_;
};
