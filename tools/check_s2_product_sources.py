"""Check a proposed S2 source inventory without building or activating a worker."""
import hashlib
import json
from pathlib import Path
import sys

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import build_s2_payload as developer
from s2 import s2_generation

REVIEW = 'b8b7ed405dc7d94a3a3f6b92afe14d63cb7fb4d777e0ceb556d9479144f0f37d'


def check_inventory(review, worker):
    # Bind even the setup entry points that are outside the developer recipe's own lock.
    hashes = {name.removeprefix('tools/'): hashlib.sha256(data).hexdigest() for name, data in worker.items()}
    if len(hashes) != len(worker) or any(not name.startswith('tools/') for name in worker):
        raise ValueError('Unexpected worker path')
    encoded = json.dumps(hashes, sort_keys=True, separators=(',', ':')).encode('ascii')
    if hashlib.sha256(encoded).hexdigest() != review['developer_inventory']:
        raise ValueError('Developer sources changed. Review the product source list again.')
    names = review['sources'] + review['replace'] + review['exclude']
    if sorted(names) != sorted(hashes):
        raise ValueError('Every worker file must have exactly one disposition')


def check(tools=TOOLS):
    raw = (tools / 's2/recipes/product_sources_v1.json').read_bytes()
    if hashlib.sha256(raw).hexdigest() != REVIEW:
        raise ValueError('Unexpected product source review revision')
    review = json.loads(raw)
    worker = developer.gpu_files(developer.files(tools), tools)
    check_inventory(review, worker)

    # The native entry points invoke the exporter and HD script in child processes.
    # Follow the same conservative import rules as the existing worker. Two optional
    # preview imports are still reachable from modules that must first be split.
    roots = ['s2/s2_setup.py', 's2/s2_gpu_setup.py', 's2/s2_export.py', 's2/run_tool.py', 'hd_textures.py']
    imports = s2_generation.closure(tools, roots)
    previews = imports.intersection(review['exclude'])
    if previews != {'track_map.py', 'veg_preview.py'}:
        raise ValueError('Recheck the optional map and vegetation dependencies')
    expected = imports | {'requirements.txt', 'recipes/s1_tracks_realesrgan_v106.json'}
    if expected - previews - set(review['replace']) != set(review['sources']):
        raise ValueError('The proposed list differs from the setup dependencies')
    return {name: len(review[name]) for name in ('sources', 'replace', 'exclude')}


if __name__ == '__main__':
    result = check()
    print('S2 product source review:', result)
    print('No product worker built. Replacement modules and a new runtime recipe are still required.')
