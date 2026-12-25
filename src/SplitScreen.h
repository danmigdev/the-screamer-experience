#pragma once

#include "Common.h"

// The two swap chains live in child windows sharing one top-level client area.
// Each seat owns its renderer, input mapping, race camera and temporal history.
int RunSplitScreen(const std::vector<std::wstring>& args, UINT width, UINT height, bool fullscreen, HWND owner);
HWND MakeSplitView(WNDCLASSEXW wc, HWND container, int seat);
