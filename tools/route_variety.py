"""Find reused source-road sections in World route manifests without game assets.

By default, compare the five World layouts in tools/route_layouts. A section is
an inclusive interval on a source's road-piece chain. Reversing it still reuses
the same geometry. Named pieces and scenery do not count toward overlap.
"""

import argparse
from dataclasses import dataclass
from itertools import combinations
import json
from pathlib import Path
import sys


LAYOUTS = Path(__file__).resolve().parent / "route_layouts"
WORLD = ("usa", "europe", "asia", "africa", "samerica")
CATEGORIES = ("same run", "alternative branches", "different routes")


@dataclass(frozen=True)
class Leg:
    route: str
    id: str
    name: str
    library: str
    sections: tuple


def section_intervals(first, last, length):
    """Return the part of the interval that can be counted exactly."""
    if min(first, last) < 0 or (length is not None and max(first, last) >= length):
        raise ValueError(f"section {first}..{last} is outside the source chain")
    if first <= last:
        return [(first, last)]
    if length is None:
        # The end of the chain is unknown, but both endpoints are in the chain.
        return [(0, last), (first, first)]
    return [(0, last), (first, length - 1)]


def merged(intervals):
    result = []
    for first, last in sorted(intervals):
        if result and first <= result[-1][1] + 1:
            result[-1] = (result[-1][0], max(result[-1][1], last))
        else:
            result.append((first, last))
    return tuple(result)


def shared_pieces(a, b):
    # The input intervals are disjoint within each leg, so every source
    # position shared across the two legs is counted once.
    return sum(
        max(0, min(a_end, b_end) - max(a_start, b_start) + 1)
        for a_start, a_end in a.sections
        for b_start, b_end in b.sections
    )


def leg_coordinates(leg_id):
    stage, branch = map(int, leg_id.split("-"))
    return stage, branch


def reachability(leg_ids):
    following = {}
    for leg_id in sorted(leg_ids, key=leg_coordinates, reverse=True):
        stage, branch = leg_coordinates(leg_id)
        left, right = f"{stage + 1}-{branch}", f"{stage + 1}-{branch + 1}"
        # Route.leaf in route_builder.py requires both exits to create a fork.
        following[leg_id] = (
            {left, right} | following[left] | following[right]
            if left in following and right in following else set()
        )
    return following


def read_layout(path, lengths, unknown):
    spec = json.loads(path.read_text(encoding="utf-8-sig"))
    legs = []
    for row in spec["legs"]:
        library = row["library"]
        length = lengths.get(library)
        intervals = []
        for segment in row.get("segments", []):
            if "section" not in segment:
                continue
            first, last = segment["section"]
            if first > last and length is None:
                unknown.add(library)
            intervals.extend(section_intervals(first, last, length))
        legs.append(Leg(path.stem, row["id"], row["name"], library, merged(intervals)))
    ids = {leg.id for leg in legs}
    if len(legs) != len(ids):
        raise ValueError(f"{path}: repeated leg IDs")
    following = reachability(ids)
    if ids != {"1-1"} | following.get("1-1", set()):
        raise ValueError("layout must start at 1-1 and every leg must be reachable")
    return legs, following


def positive_int(value):
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected a positive integer, got {value!r}") from None
    if number <= 0:
        raise argparse.ArgumentTypeError(f"expected a positive integer, got {value!r}")
    return number


def chain_length(value):
    library, sep, length = value.rpartition("=")
    if not library or not sep:
        raise argparse.ArgumentTypeError("expected LIBRARY=PIECES, e.g. SR:6=240")
    return library, positive_int(length)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("layouts", nargs="*", type=Path, help="route JSON files (default: five World routes)")
    parser.add_argument("--chain-length", action="append", default=[], type=chain_length,
                        help="source chain length as LIBRARY=PIECES (repeat for wrapped sections)")
    parser.add_argument("--min-pieces", type=positive_int, default=1, help="minimum shared pieces to report")
    parser.add_argument("--top", type=positive_int, default=8, help="examples printed per comparison group")
    parser.add_argument("--fail-on", choices=("same-run", "any"), help="return 1 on matching overlap")
    args = parser.parse_args(argv)

    lengths = dict(args.chain_length)
    unknown = set()
    paths = args.layouts or [LAYOUTS / f"{name}.json" for name in WORLD]
    legs, following = [], {}
    for path in paths:
        try:
            route_legs, reachable = read_layout(path, lengths, unknown)
            if path.stem in following:
                raise ValueError(f"repeated route name {path.stem!r}")
        except (OSError, ValueError, KeyError, TypeError) as error:
            parser.error(f"{path}: {error}")
        legs.extend(route_legs)
        following[path.stem] = reachable

    results = {category: [] for category in CATEGORIES}
    for a, b in combinations(legs, 2):
        if a.library != b.library:
            continue
        count = shared_pieces(a, b)
        if count < args.min_pieces:
            continue
        if a.route != b.route:
            category = "different routes"
        elif b.id in following[a.route][a.id] or a.id in following[a.route][b.id]:
            category = "same run"
        else:
            category = "alternative branches"
        results[category].append((count, a, b))

    if unknown:
        print("Partial wrap counts (supply --chain-length): " + ", ".join(sorted(unknown)), file=sys.stderr)
    print(f"{len(paths)} routes, {len(legs)} legs, at least {args.min_pieces} shared road pieces per match")
    for category, matches in results.items():
        print(f"{category}: {len(matches)} overlaps")
        for count, a, b in sorted(matches, key=lambda row: row[0], reverse=True)[:args.top]:
            print(f"  {count:3}  {a.library:8}  {a.route}/{a.id} {a.name} | {b.route}/{b.id} {b.name}")
    failed = args.fail_on == "same-run" and results["same run"]
    failed = failed or args.fail_on == "any" and any(results.values())
    if failed:
        return 1
    if args.fail_on and unknown:
        # An incomplete chain makes the absence of an overlap inconclusive.
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
