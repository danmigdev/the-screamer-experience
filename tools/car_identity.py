"""Match a model member to its runtime slot before inspecting one exported car."""

import math
from pathlib import Path
import re

import scr3d


def add_arguments(parser, *, shadow=False):
    parser.add_argument('--extract', required=True, type=Path, help='the extraction used to make the track')
    parser.add_argument('--track', required=True, help='source track, e.g. MAP1, including for its reverse layout')
    if shadow:
        parser.set_defaults(member='AUTO00.3DX', slot=0)
    else:
        parser.add_argument('--member', required=True, type=str.upper, help='car model member, e.g. AUTO01.3DX')
        parser.add_argument('--slot', type=int, required=True, help='zero-based model owner in the SCRM')


def identify(scrm, args):
    """Match both the member and the slot. The exporter skips missing members."""
    if not re.fullmatch(r'AUTO[0-9]{2}\.3DX', args.member) or not re.fullmatch(r'MAP[0-9]+', args.track):
        raise ValueError('Expected a car member (AUTOnn.3DX) and a source track (MAPn)')
    if not 0 <= args.slot < 16:  # ScreamerScene::Load ignores higher owner numbers
        raise ValueError('Model slot must be in 0..15')
    name = Path(args.member).stem.lower()
    bodies = [p for p in scrm.parts if p['kind'] == 1 and (p['owner'] == args.slot or p['name'] == name)]
    if (len(bodies) != 1 or bodies[0]['name'] != name or bodies[0]['owner'] != args.slot
            or not bodies[0]['count'] or not math.isfinite(bodies[0]['radius'])):
        raise ValueError(f'{scrm.path}: expected one {name} body in model slot {args.slot}')
    body = bodies[0]
    source = args.extract / (args.track + 'H') / args.member
    pivots = scr3d.wheel_pivots(scr3d.parse_object(source.read_bytes()))
    if len(pivots) != 4:
        raise ValueError(f'{source}: expected four wheel pivots')

    # Compare in the member's 1/256 metre units. A rebuilt wheel may have
    # moved out to its tread centre on the same side, height and axle.
    def centres(kind):
        return sorted(tuple(round(v * 256) for v in p['offset']) for p in scrm.parts
                      if p['kind'] == kind and p['owner'] == args.slot and p['count'])

    def corner(x, y, z):
        return x > 0, y, z

    hubs = centres(3)
    expected = {corner(*p): abs(p[0]) for p in pivots.values()}
    outboard = (body['radius'] <= -2 and len(expected) == 4 and {corner(*h) for h in hubs} == expected.keys()
                and all(abs(h[0]) > expected[corner(*h)] for h in hubs))
    if len(hubs) != 4 or centres(2) != hubs or (hubs != sorted(pivots.values()) and not outboard):
        raise ValueError(f'{scrm.path}: wheels in slot {args.slot} do not match {source}')
    return body
