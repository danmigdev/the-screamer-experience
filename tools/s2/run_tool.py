"""Runs one of the tools in tools/ under `python -I` (isolated mode puts no script directory on
sys.path, so the tools' sibling imports need it added):

    python -I tools\\s2\\run_tool.py track_map.py work\\agent_s2\\tracks\\S2MAP1D.scrm map.png
    python -I tools\\s2\\run_tool.py track_check.py work\\agent_s2\\tracks\\S2MAP1D.scrm
"""

import os
import runpy
import sys

TOOLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


def main():
    script = os.path.join(TOOLS, sys.argv[1])
    sys.path.insert(0, os.path.dirname(os.path.abspath(script)))
    sys.path.insert(1, os.path.abspath(TOOLS))
    sys.argv = [script] + sys.argv[2:]
    runpy.run_path(script, run_name="__main__")


if __name__ == "__main__":
    main()
