#pragma once

// Handles native installation commands and dispatch from an installed root tse.exe.
// Returns false for an ordinary development/runtime executable without an install marker.
bool HandleInstallation(int argc, wchar_t** argv, int& exitCode);
