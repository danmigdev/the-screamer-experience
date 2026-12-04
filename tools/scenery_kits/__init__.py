r"""Regional scenery kits: procedural 3D models and textures (all made by code) that dress the
legs of the world routes so each region reads as itself and consecutive legs do not repeat.

Interface for the route builder (feat/world-routes)
---------------------------------------------------

    from scenery_kits import Leg, GroundSet, SceneryItem, dress_leg, REGIONS
    dressing = dress_leg(leg, region, seed, options)

leg (scenery_kits.Leg):
    centres   list of (n, 3) road centre lines in metres (one per branch; a fork's two arms)
    widths    list of (n,) road widths (m, edge to edge) at those points
    banks     list of (n,) banks in radians (optional)
    ground    GroundSet(tris (m, 3, 3), cls (m,), ids (m,)): the leg's terrain and ground-fill
              triangles with a class each: 'road', 'terrain', 'fill', 'rock', 'water', 'other';
              ids = the caller's numbering (e.g. first index / 3 in the .scrm)
    scenery   [SceneryItem(id, lo, hi, name, kind)]: existing scenery boxes to avoid (and judge)
    obstacles optional (k, 3, 3) triangles of other geometry to keep clear of
    length    metres; closed (circuit); section (s0, s1) to dress only a stretch (optional)
    Leg.from_scrm(path, section=None) builds all of this from an exported .scrm.

region: one of REGIONS (below).
seed:   any int; the same leg, region and seed give the same dressing.
options (dict, all optional):
    budget            triangle budget of the dressing (default 220 000 per leg)
    avoid_landmarks   tags of landmarks used by the previous legs, or allotted to other legs of
                      the run: never placed again (round 3: no fallback to an avoided one)
    landmarks         tags wanted on this leg, in order (an allotment, see allot_landmarks)
    max_landmarks     landmarks per leg (default 2: one within the first 300 m, one further on;
                      None = one per 650 m window); unused quota is left empty, never repeated
    allow_repeat_landmarks  True lets a leg reuse avoided landmarks (off by default)
    density           multiplier of every scatter density (default 1.0)
    res               grid resolution in metres (default 1.0)
    no_retexture      True keeps the leg's ground textures
    log               print-like function

Dressing (returned):
    geometry      dict of arrays in the exporter's vertex terms: P (N, 3), N (N, 3), UV (N, 2)
                  (0..256 over the material), C (N, 4) colour 0..1 (tint x baked occlusion),
                  M (N,) material index into geometry['mats'] (-1 = flat colour), F (N,) pattern
                  word (5 / 6 / 0, bit 14 = vertex colour multiplies the texel, bits 8..13 depth
                  layer), T (K, 3) triangles (front = cross(p1 - p0, p2 - p0))
    materials     {name: painter.Material}: every texture used (atlas size + HD painting)
    retexture     (ids, names): ground triangle ids -> new ground material names
    removals      ids of leg.scenery items that contradict the region
    landmarks     tags of the landmarks placed (pass them on as avoid_landmarks)

Landmarks of a whole route or run (round 3):
    landmark_pool(region)                    -> [tags] the region's kit can place
    allot_landmarks([(leg_id, region)], avoid=(), per_leg=2, seed=0) -> {leg_id: [tags]}
        distributes tags so that no tag is used twice over all the given legs (e.g. the 15
        legs of a route), every leg with a kit gets one as long as its family has any left, a
        second one where the pool allows. Dress each leg with options landmarks=<its tags>,
        avoid_landmarks=<the tags of every other leg> (plus the ancestors' placed ones).
    objects       placed objects (element, variant, position, yaw, scale, band, triangles)
    plants        plant placements (species, variant, position, yaw, scale): for a VEG1-capable
                  caller that wants instancing instead of the baked trees
    budget        triangles by category and band, total and limit
    apply.apply_dressing(scrm_in, dressing, scrm_out) writes it into a .scrm (track part, atlas
    rows, HD pack, VEG1 ranges); apply.export_dressed() runs the exporter in-process and dresses.
"""

from .terrain import Leg, GroundSet, SceneryItem  # noqa: F401

REGIONS = [
    "savanna", "sahel", "equatorial", "russia_steppe", "russia_taiga", "russia_winter", "india_plains",
    "india_hills", "rajasthan", "southern_italy", "mediterranean", "andes", "atacama", "patagonia", "amazon_edge",
    "usa_prairie", "usa_southwest", "usa_appalachia", "china",
]


class Dressing:
    def __init__(self, region, seed):
        self.region, self.seed = region, seed
        self.geometry = None
        self.materials = {}
        self.retexture = (None, None)
        self.removals = []
        self.landmarks = []
        self.objects = []
        self.plants = []
        self.budget = {}
        self.notes = []
        self.remove_tris = None     # host triangles (global ids) replaced by the region's objects
        self.sky = None             # (panorama rows, fog, zenith) of the region
        self.drop_host_plants = False

    def summary(self):
        b = self.budget
        lines = ["%s (seed %d): %d triangles of %d; %d objects; %d landmarks %s; %d ground triangles retextured; "
                 "%d removals; %d materials" % (self.region, self.seed, b.get("total", 0), b.get("limit", 0),
                                                 len(self.objects), len(self.landmarks), self.landmarks,
                                                 0 if self.retexture[0] is None else len(self.retexture[0]),
                                                 len(self.removals), len(self.materials))]
        lines.append("  by category: " + ", ".join("%s %d" % kv for kv in sorted(b.get("by_category", {}).items())))
        lines.append("  by band: " + ", ".join("%s %d" % kv for kv in sorted(b.get("by_band", {}).items())))
        return "\n".join(lines + ["  " + n for n in self.notes])


def _snowy(leg):
    """True when the host's natural ground is mostly snow (bright, unsaturated texels)."""
    src = getattr(leg, "source", None)
    g = leg.ground
    if src is None or g.mats is None or not len(g):
        return False
    import numpy as np
    sel = np.isin(g.cls, ["terrain", "fill"])
    if not sel.any():
        return False
    atlas = np.frombuffer(src.atlas, np.uint8).reshape(-1, 4)
    keys, counts = np.unique(g.mats[sel], axis=0, return_counts=True)
    snow = total = 0.0
    for (b, z), c in zip(keys, counts):
        w, h = (int(z) & 0xFFFF) + 1, (int(z) >> 16) + 1
        vv, uu = np.mgrid[0:h:4, 0:w:4]
        rgb = atlas[np.clip(int(b) + vv * 256 + uu, 0, len(atlas) - 1), :3].reshape(-1, 3).astype(float).mean(0)
        total += c
        if rgb.min() > 160 and rgb.max() - rgb.min() < 40:
            snow += c
    return total > 0 and snow / total > 0.4


def dress_leg(leg, region, seed=0, options=None):
    """Dresses a leg with the region's kit; see the module docstring."""
    from . import kits, terrain, hostscan
    options = dict(options or {})
    log = options.get("log", print)
    if region in ("russia_steppe", "russia_taiga") and options.get("season", "auto") == "auto" and _snowy(leg):
        log("  host is snowy: %s dressed as russia_winter" % region)
        region = "russia_winter"
    kit = kits.get(region)
    grid = terrain.Grid(leg, res=options.get("res", 1.0))
    slots, removed = None, None
    if hasattr(leg, "track") and options.get("replace_host_objects", True) and kit.replace_classes:
        # host buildings, walls and hedges that contradict the region: removed, their places
        # filled with the region's (the grid is rebuilt without their footprints)
        scan = hostscan.scan(leg, grid, log)
        removed, slots = hostscan.plan_replacements(scan, grid, kit.replace_classes)
        if len(removed):
            leg.set_removed(removed)
            grid = terrain.Grid(leg, res=options.get("res", 1.0))
        log("  host replacement: %d triangles removed; slots: %s" % (
            len(removed), ", ".join("%s %d" % (k, len(v)) for k, v in slots.items())))
    d = kit.dress(leg, grid, seed, options, slots=slots)
    d.remove_tris = removed
    return d


def landmark_pool(region):
    """Tags of the landmarks the region's kit can place (its own and the catalogue's)."""
    from . import kits
    kit = kits.get(region)
    return [e.tag for e in kit.landmark_elements()]


def landmark_info(region):
    """[(tag, category, radius m)] of the region's landmarks."""
    from . import kits
    kit = kits.get(region)
    return [(e.tag, e.category, e.radius) for e in kit.landmark_elements()]


def allot_landmarks(legs, avoid=(), per_leg=2, seed=0):
    """Allots landmark tags to legs so that none is used twice: legs = [(leg_id, region or None)]
    (None = an undressed leg), avoid = tags already used. Round robin: every leg gets its first
    tag before any gets a second; legs with the smallest remaining pool choose first; far
    features (hill towns, forts, mesas) come after the others. Returns {leg_id: [tags]}."""
    import numpy as np
    rng = np.random.default_rng(seed)
    used = set(avoid)
    out = {lid: [] for lid, _ in legs}
    pools = {}
    for i, (lid, region) in enumerate(legs):
        if not region:
            continue
        info = landmark_info(region)
        near = [t for t, c, _ in info if c != "far"]
        far = [t for t, c, _ in info if c == "far"]
        near = [near[k] for k in rng.permutation(len(near))]
        pools[lid] = (i, near + far)
    for rnd in range(per_leg):
        order = sorted(pools, key=lambda lid: (len([t for t in pools[lid][1] if t not in used]), pools[lid][0]))
        for lid in order:
            cand = [t for t in pools[lid][1] if t not in used]
            if cand:
                out[lid].append(cand[0])
                used.add(cand[0])
    return out
