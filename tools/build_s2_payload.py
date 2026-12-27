"""Build the separate, opt-in local S2 setup worker. Never extend the S1 payload."""

import argparse
import hashlib
import json
from pathlib import Path
import sys

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
from build_generation_payload import generation_zip

# Review the complete developer closure before adding any other recipe here.
RECIPE = "a66b4ea2d4c7adcd7ab5b9ea997fc1ee0b7dd3d2ecfb788c044d081d50277710"
GPU_RECIPE = "9b3520baebdb10bd5032262927daae369cc7991f343804711b5ec9f3b170cc97"


def files(tools=TOOLS):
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


def gpu_files(offline, tools=TOOLS):
    # The original offline worker is an unchanged subset. Keep its identity
    # stable across upgrades while binding GPU receipts to the full extension.
    def checked(path, expected):
        name = "tools/" + path
        blob = sources[name] if name in sources else (tools / path).read_bytes()
        if hashlib.sha256(blob).hexdigest() != expected:
            raise ValueError("unapproved S2 GPU worker input " + path)
        sources[name] = blob
        return blob

    sources = dict(offline)
    recipe = json.loads(checked("s2/recipes/developer_gpu_v1.json", GPU_RECIPE))
    if recipe["base"] != key(offline["tools/s2/recipes/developer_v1.json"]):
        raise ValueError("S2 GPU recipe does not match the offline worker")
    checked("s2/s2_gpu_packs.py", recipe["driver"])
    checked("s2/s2_generate.py", recipe["runner"])
    s1 = json.loads(checked("recipes/s1_tracks_realesrgan_v106.json", recipe["s1_recipe"]))
    for path in ("s1_upscaler.py", "s1_gpu.py"):
        checked(path, s1["tools"][path])
    sources["tools/s2/s2_gpu_setup.py"] = (tools / "s2/s2_gpu_setup.py").read_bytes()
    return dict(sorted(sources.items()))


def key(data):
    normalized = json.dumps(json.loads(data), sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(normalized.encode("ascii")).hexdigest()


def include(output):
    offline = files()
    sources = gpu_files(offline)
    data = generation_zip(sources)
    with output.open("w", newline="\n", encoding="ascii") as out:
        out.write("static constexpr unsigned char kS2Worker[] = {\n")
        for i in range(0, len(data), 24):
            out.write(",".join(map(str, data[i:i+24])) + ",\n")
        out.write("};\n")
        out.write(f'static constexpr char kS2WorkerId[] = "{hashlib.sha256(generation_zip(offline)).hexdigest()}";\n')
        out.write(f'static constexpr char kS2ArchiveId[] = "{hashlib.sha256(data).hexdigest()}";\n')
        gpu = key(sources["tools/s2/recipes/developer_gpu_v1.json"])
        base = key(sources["tools/s2/recipes/developer_v1.json"])
        out.write(f'static constexpr char kS2GpuRecipe[] = "{gpu}";\n')
        out.write(f'static constexpr char kS2OfflineRecipe[] = "{base}";\n')
        out.write("static constexpr ToolchainSetup::Resource kS2Files[] = {\n")
        for name, blob in sources.items():
            out.write(f'    {{"{name}", nullptr, {len(blob)}, "{hashlib.sha256(blob).hexdigest()}"}},\n')
        out.write("};\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    include(parser.parse_args().output)
