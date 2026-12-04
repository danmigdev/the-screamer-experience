"""Illustrated route maps (tools/route_art.py): the map painter, the node icons and the engine's
map texture / icon atlas. Everything is drawn by code in our own style; icons rendered from the
games' own geometry are written under work\\ only."""

import ctypes
import os
import sys

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(TOOLS)
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)


def low_priority(threads=4):
    """Below-normal priority and at most `threads` threads for numpy / scipy (the CPU rules of
    the parallel agents)."""
    for k in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
        os.environ[k] = str(threads)
    try:
        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)
    except (AttributeError, OSError):
        pass
