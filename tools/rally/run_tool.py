"""Runs one of the Screamer 1 tools in tools\\ under `python -I` (isolated mode leaves the
script's own directory off sys.path, so tools\\ is added here first).

    python -I tools\\rally\\run_tool.py track_map work\\agent_rally\\scrm\\RALLY1_WALES.scrm map.png
    python -I tools\\rally\\run_tool.py track_check work\\agent_rally\\scrm\\RALLY1_WALES.scrm
"""

import os
import runpy
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)


def main():
    name = sys.argv[1]
    if not name.replace("_", "").isalnum():
        sys.exit("bad tool name")
    path = os.path.join(TOOLS, name + ".py")
    if not os.path.exists(path):
        path = os.path.join(HERE, name + ".py")
    sys.path[:0] = [os.path.dirname(path), TOOLS]
    sys.argv = [path] + sys.argv[2:]
    runpy.run_path(path, run_name="__main__")


if __name__ == "__main__":
    main()
