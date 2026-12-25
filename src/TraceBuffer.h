#pragma once

#include <cstddef>

// A measured render run records one initial pose and one per frame. Leave one
// spare record so the CRT never reaches its flush boundary on the last frame.
// Unbounded captures and simulations continue streaming as they go.
constexpr size_t TraceBufferBytes(int frames, size_t header, size_t record)
{
    constexpr size_t limit = 64 * 1024 * 1024;
    if (frames <= 0 || !record || header >= limit) return 0;
    const size_t count = size_t(frames) + 2;
    if (count > (limit - header) / record) return 0;
    // The Windows CRT rounds a supplied buffer down to an even size.
    const size_t bytes = header + count * record;
    return bytes + (bytes & 1);
}
