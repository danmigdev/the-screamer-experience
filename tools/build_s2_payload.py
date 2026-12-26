"""Build the separate, opt-in local S2 setup worker. Never extend the S1 payload."""

import argparse
import hashlib
from pathlib import Path
import sys

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
from build_generation_payload import generation_zip

# Review the complete developer closure before adding any other recipe here.
RECIPE = "a66b4ea2d4c7adcd7ab5b9ea997fc1ee0b7dd3d2ecfb788c044d081d50277710"


def files(tools=TOOLS):
    import json
    name = "s2/recipes/developer_v1.json"
    data = (tools / name).read_bytes()
    if hashlib.sha256(data).hexdigest() != RECIPE:
        raise ValueError("unapproved S2 setup recipe")
    recipe = json.loads(data)
    result = {"tools/" + name: data}
    for path, digest in {**recipe["tools"], "s2/s2_generation.py": recipe["driver"]}.items():
        raw = (tools / path).read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError("changed S2 worker input " + path)
        result["tools/" + path] = raw
    for name in ("s2/s2_generate.py", "s2/s2_setup.py"):
        result["tools/" + name] = (tools / name).read_bytes()
    return dict(sorted(result.items()))


def include(output):
    sources = files()
    data = generation_zip(sources)
    with output.open("w", newline="\n", encoding="ascii") as out:
        out.write("static constexpr unsigned char kS2Worker[] = {\n")
        for i in range(0, len(data), 24):
            out.write(",".join(map(str, data[i:i+24])) + ",\n")
        out.write("};\n")
        out.write(f'static constexpr char kS2WorkerId[] = "{hashlib.sha256(data).hexdigest()}";\n')
        out.write("static constexpr ToolchainSetup::Resource kS2Files[] = {\n")
        for name, blob in sources.items():
            out.write(f'    {{"{name}", nullptr, {len(blob)}, "{hashlib.sha256(blob).hexdigest()}"}},\n')
        out.write("};\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    include(parser.parse_args().output)
