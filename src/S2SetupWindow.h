#pragma once

#include <functional>
#include <string>

struct S2Request
{
    std::wstring root, originals, tier, content, gpuOverlay;
};

// Empty stages are cancellation polls. The final stage closes the cancellation
// window before publishing a version or accepting an already verified one.
using S2Feedback = std::function<void(const std::string&, size_t, size_t, bool)>;
using S2Prepare = std::function<void(const S2Request&, const S2Feedback&)>;
int RunS2SetupWindow(const S2Request& initial, const S2Prepare& prepare);
