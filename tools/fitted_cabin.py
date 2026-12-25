"""Fitted cockpit construction for the rebuilt body stages.

The driver's reference camera, instrument measurements and texture crops stay
with their own picture. All dimensions below describe the new upholstery and
hardware. The metal and glass of the current car determine the available space.
"""

import copy
import math
from pathlib import Path

import numpy as np

import dash3d

# Flat cabin surfaces carry the material in the otherwise unused texture
# size field. Keep these roles in sync with CabinFinish.hlsli.
LEATHER = 0x43420001
RUBBER = 0x43420002
SATIN = 0x43420003
TEXTILE = 0x43420004
PLASTIC = 0x43420005


# Graphics archive members, in the same order as the cockpit pictures.
MEMBERS = ('AUTO01.3DX', 'AUTO02.3DX', 'AUTO03.3DX', 'AUTO04.3DX', 'AUTO05.3DX', 'AUTO06.3DX')


def matches_body(car):
    """Match both rolling parts at each source pivot, then verify the glazing."""
    slot = car.model
    if not 1 <= slot <= len(MEMBERS) or car.name.lower() != Path(MEMBERS[slot - 1]).stem.lower():
        return False
    if getattr(car, 'body_revision', 0.) not in (-1., -2., -9., -10.):
        return False
    pivots = getattr(car, 'source_pivots', None)
    if not pivots or len(pivots) != 4:
        return False
    parts = [p for p in car.parts if p['owner'] == slot]
    if sum(p['kind'] == 1 for p in parts) != 1:
        return False

    def offsets(kind):
        return sorted(tuple(x * 256 for x in p['offset']) for p in parts if p['kind'] == kind and p['count'])

    centres = offsets(2)
    if len(centres) != 4 or centres != offsets(3):
        return False
    corners = {(x > 0, z > 0): (abs(x), y, z) for x, y, z in pivots.values() if x and z}
    if len(corners) != 4 or len({(x > 0, z > 0) for x, y, z in centres}) != 4:
        return False
    for x, y, z in centres:
        span, height, axle = corners[x > 0, z > 0]
        if (height, axle) != (y, z) or abs(x) < span:
            return False
    return bool(car.glass_info()[2].any())


def _indicator_bank(rows, gears, sprites, palette, mask):
    """Read the high-resolution cockpit's neutral and forward symbols.

    A row identifies the first sprite, two rows give the gauge pivots,
    then neutral and the forward gears give top-left anchors. Some lists
    have spare anchors. Only the gearbox specifies the size of the bank.
    """
    import scrspr
    if (gears < 1 or len(rows) < 4 + gears or len(rows[0]) < 2
            or type(rows[0][1]) is not int or not 0 <= rows[0][1] <= len(sprites) - gears - 1):
        raise ValueError('Incomplete cockpit indicator bank')
    start = rows[0][1]
    frames = []
    for gear, row in enumerate(rows[3:4 + gears]):
        if len(row) < 2 or any(type(v) is not int for v in row[:2]):
            raise ValueError('Invalid cockpit indicator anchor')
        x, y = row[:2]
        sprite = sprites[start + gear]
        pixels = sprite['idx']
        h, w = pixels.shape
        right, bottom = x + w, y + h
        if (w != sprite['w'] or h != sprite['h'] or not 0 < w <= 256 or not 0 < h <= 256
                or sprite['dx'] or sprite['dy'] or x < 0 or y < 0 or bottom > mask.shape[0]
                or right > mask.shape[1] or not pixels.any() or not mask[y:bottom, x:right].all()):
            raise ValueError('Invalid cockpit indicator image or position')
        frames.append((x, y, scrspr.to_rgba(pixels, palette)))
    return frames


def indicator_frames(rows, gears, sprites, palette, panels, mask):
    """Match the full bank to one measured inset."""
    frames = _indicator_bank(rows, gears, sprites, palette, mask)
    matches = list(panels)
    for x, y, rgba in frames:
        h, w = rgba.shape[:2]
        matches = [p for p in matches if p['box'][0] <= x and p['box'][1] <= y
                   and p['box'][2] >= x + w and p['box'][3] >= y + h]
    if len(matches) != 1:
        raise ValueError('Cockpit indicator needs exactly one measured panel')
    return matches[0], frames


def fit_lenses(lenses, frames):
    """Keep the original dark faces and change only each switched disc."""
    ordered = sorted(lenses, key=lambda lamp: lamp['func'][1])
    if [lamp['func'][1] for lamp in ordered] != list(range(len(frames))):
        raise ValueError('Expected one measured lens per gear')
    for lamp, (x, y, rgba) in zip(ordered, frames):
        cx, cy = lamp['c']
        h, w = rgba.shape[:2]
        dx = max(abs(x - cx), abs(x + w - cx))
        dy = max(abs(y - cy), abs(y + h - cy))
        if math.hypot(dx, dy * dash3d.ASPECT_Y) > lamp['r']:
            raise ValueError('Cockpit indicator outside its measured lens')
    for lamp, frame in zip(ordered, frames):
        # The live artwork already contains a bright glyph on dark segments.
        lamp.update(indicator=frame, emission=1.5)


def fit_indicators(art, slot, spec):
    """Use the measured round lenses or one shared display for the live bank."""
    import s1_drive_data
    import scrspr
    lenses = [lamp for lamp in spec['lamps']
              if isinstance(lamp.get('func'), tuple) and lamp['func'][0] == dash3d.LAMP_GEAR]
    root = Path(art.extract)
    text = (root / 'GEN' / 'CARS.DTR').read_text(encoding='latin-1')
    cars = [c for c in s1_drive_data.parse_cars(text) if c['model'] == slot]
    counts = {c['gears'] for c in cars}
    if len(counts) != 1:
        raise ValueError('Expected one gearbox size for this cockpit')
    rows = [values for _, values in s1_drive_data._value_lines(text, 'CARS.DTR', 'COCK%02dH' % slot)]
    sprites = scrspr.read_spr(root / 'GAME' / 'GAMEH.SPR')
    if lenses:
        fit_lenses(lenses, _indicator_bank(rows, counts.pop(), sprites, art.palette, art.mask))
        return
    panel, frames = indicator_frames(rows, counts.pop(), sprites, art.palette, spec['insets'], art.mask)
    panel['indicators'] = frames
    # In some pairs the artwork under the unlit digits changes too.
    # Both versions share one atlas, just as both paints share one mesh.
    if any(not c['automatic'] for c in cars):
        indices, opaque = art.read_panel(root / 'GAME' / ('COCK%02dBH.PKC' % slot))
        panel['alternate_marks'] = inactive_marks(frames, art.rgb, art.palette[indices], opaque)


def inactive_marks(frames, original, alternate, opaque):
    """Only the differing pixels behind the symbols, once per physical anchor."""
    marks = []
    used = np.zeros(opaque.shape, bool)
    for x, y, image in frames:
        h, w = image.shape[:2]
        box = np.s_[y:y+h, x:x+w]
        changed = np.any(original[box] != alternate[box], axis=2) & opaque[box] & ~used[box]
        if changed.any():
            marks.append((x, y, np.dstack((alternate[box], changed.astype(np.uint8) * 255))))
            used[box] |= changed
    return marks


def dashboard(ck, spec):
    import measured_details
    # Both builders place controls from the local picture. Only a fitted
    # cabin can attach the live indicator bank to the measured controls.
    layout = measured_details.layout(ck.art, spec)
    if not matches_body(ck.car):
        return dash3d.DashKit(ck, layout)
    fit_indicators(ck.art, ck.car.model, layout)
    return FittedCabin(ck, layout)


def within(triangles, lower, upper):
    """Triangles intersecting a working box, conservatively including edges."""
    keep = (triangles.max(axis=1) >= lower) & (triangles.min(axis=1) <= upper)
    return triangles[keep.all(axis=1)]


class FittedCabin(dash3d.DashKit):
    def __init__(self, ck, spec):
        if not matches_body(ck.car):
            raise ValueError('Fitted cabin requires the matching rebuilt body, glazing and wheel pivots')
        super().__init__(ck, spec)
        car, eye = self.car, self.E
        # Mirrors, trim on the outside of windows and the wheelhouse returns
        # do not define the dashboard envelope. Include all actual panes.
        pattern = car.pattern
        exterior = (pattern >> 29 < 6) & ((pattern & 255) != self.c3.PATTERN_MIRROR)
        self.outer = car.T[exterior]
        self.T = within(self.outer, (-np.inf, ck.floor_y, eye[2] - 2.),
                        (np.inf, ck.roof_y + .02, eye[2] + .1))
        self.hide = (ck.wall if ck.leather is None else ck.leather).astype(float)
        self.piping = np.minimum(self.hide * 1.28 + 8, 255.)
        self.rubber = ck.trim * .53
        self.info['design'] = 'fitted'
        self.info['single_seat'] = self.single
        self.info['vents'] = []
        self.knob_mounts = []

    def build(self, dial_hd=None):
        super().build(dial_hd)
        # A uniform steering height would hide the scales behind the
        # wheel. Frame the dials through the rim, adjusting the column
        # height to the highest scale. Keep the glove on each outer grip.
        slopes = []
        for dial in self.dials.values():
            upper = dial['centre'] + dial['up'] * dial['radius'] - self.E
            slopes.append(upper[1] / upper[2])
        drop = np.clip(.228 + .1 * (min(slopes) - .21), .228, .24)
        # A low row of gear lamps must also clear the top of the hub.
        # Bring the rim towards the torso and steepen the column so its
        # lower support no longer crosses the lamp strip.
        # Only the low round lenses require this fit. Vertical displays
        # and a shared LCD are already between the primary instruments.
        gears = any(fn == dash3d.LAMP_GEAR and not name.startswith('indicator_')
                    for name, fn, _, _, _ in self.lamps)
        self.low_pad = gears or any(fn == dash3d.LAMP_SHIFT for _, fn, _, _, _ in self.lamps)
        if gears:
            drop = .236
        elif self.single:
            drop = max(drop, .234)
        reach = .303 if gears else .324
        self.wheel_tilt = math.radians(30 if gears else 22)
        self.wheel_radius = .20 if gears else .185
        self.wheel_centre = self.E + (0., -drop, -reach)
        self.grip_angle = math.radians(86 if self.single else 80)
        self.dash_recess = .41 - reach
        self.wiper_standoff = .023 if self.single else .022
        return self

    def line_inside(self, mesh, anchor, clearance):
        """Keep the new trim behind every pane and the wheelhouse returns.

        Bound each group of rays by its segment box before testing against
        the full shell. This includes the liners without intersecting every
        trim point against all of the high-detail window edges.
        """
        points = np.asarray(mesh.P)
        origin = np.asarray(anchor)
        t = self.car.T
        low, high = t.min(1), t.max(1)
        moves = 0
        for start in range(0, len(points), 48):
            p = points[start:start+48]
            lo = np.minimum(origin, p.min(0)) - clearance
            hi = np.maximum(origin, p.max(0)) + clearance
            selected = ((high >= lo) & (low <= hi)).all(axis=1)
            if selected.any():
                delta = p - origin
                length = np.linalg.norm(delta, axis=1)
                direction = delta / np.maximum(length[:, None], 1e-8)
                hits, _ = self.c3.ray_tris(origin, direction, t[selected])
                clip = hits < length + clearance
                p[clip] = origin + direction[clip] * (hits[clip,None] - clearance)
                moves += int(clip.sum())
        mesh.P[:] = list(points)
        return moves

    def build_dash_body(self):
        super().build_dash_body()
        # The wings can project beyond the glass. A horizontal ray through
        # an outer station above the bonnet can miss a raked pane entirely.
        # Check the final loft from a known point inside the cabin instead.
        anchor = np.array((0., self.E[1] - .36, self.E[2] - .22))
        self.info['loft_clearance_moves'] = self.line_inside(self.mesh, anchor, .052)
        self.place_T[-1] = self.mesh_tris(self.mesh)

    def tube_path(self, m, pts, radius, colours, sides=8, period=1):
        """Close the exposed ends with short rubber boots on the supporting panel."""
        super().tube_path(m, pts, radius, colours, sides, period)
        c3 = self.c3
        for tip, neighbour in ((pts[0], pts[1]), (pts[-1], pts[-2])):
            x, y, _ = self.to_pic(tip)
            panel, _ = self.place(x, y)
            if panel is None or np.linalg.norm(tip - panel) < radius:
                continue
            along = c3.nrm(neighbour - tip)
            joint = tip + along*radius
            c3.tube(m, [joint, tip, panel], [1.15*radius, 1.22*radius, 1.19*radius],
                    self.rubber, sides=10)
            c3.torus(m, joint, along, 1.13*radius, .12*radius, self.ck.wall*.78, nu=12, nv=5)

    def build_knob(self, knob):
        """Seat a control on the crest if its collar straddles the rolled rim."""
        base = self.local(*knob['c'])
        if base is None or not hasattr(self, 'cluster'):
            return super().build_knob(knob)
        # Probe both the raised surround and the actual backing at the
        # collar's perimeter. Depth is measured along the camera axis.
        t = np.arange(12) * (math.pi / 6)
        radial = np.cos(t)[:, None] * self.right + np.sin(t)[:, None] * self.up
        ray = self.at(*knob['c'], 1.) - self.E
        radius = self.px(1.) * knob['r']
        rays = ray + radial * (1.6 * radius)
        cuts = dict(self.ranges)
        rim = self.mesh_tris(self.mesh, cuts['cluster'])[:cuts['dials'] - cuts['cluster']]
        hits, _ = self.c3.ray_tris(self.E, rays, rim)
        length = knob.get('length', .018)
        if hits.min() >= (base['p'] - self.E) @ self.fwd - length:
            return super().build_knob(knob)

        # The lower edge of the hood curves away from the driver. Return
        # the sleeve into that surface while keeping the cap concentric
        # with its picture at the nearer depth.
        backing, _ = self.c3.ray_tris(self.E, rays, self.place_T[0])
        seat = self.cluster['D'] - .003
        if not np.isfinite(backing).all() or backing.min() < seat or length >= seat:
            return super().build_knob(knob)
        # The door meets the backing at the original control footprint.
        # Keep that attachment separate from the projecting knob and its
        # sleeve so this local detail cannot move an entire door.
        mount = copy.copy(self)
        mount.mesh = self.c3.Mesh()
        dash3d.DashKit.build_knob(mount, knob)
        start = len(self.mesh.P)
        shape = [(1.6, backing + .003), (1.6, seat + .002), (1.38, seat),
                 (1., seat), (.9, seat - length * .9), (0., seat - length)]
        points = np.stack([self.E + (ray + radial * (scale * radius)) *
                           np.asarray(depth)[..., None] for scale, depth in shape], axis=1)
        side = radial - (radial @ ray)[:, None] * self.fwd
        face = np.broadcast_to(-self.fwd, side.shape)
        normals = np.stack([side, side + face, face, side + face, side + face, face], axis=1)
        colours = [self.M[m].colour for m in ('dark', 'rim', 'rim', 'black', 'silver', 'chrome')]
        self.grid(self.mesh, points, 'bolt', normals, closed=True, normals=normals, colour=colours)
        if knob.get('marker', True):
            mark = self.E + ray * (seat - length - .0003)
            size = radius * (seat - length)
            ids = [self.V(self.mesh, mark + size * (x * self.right + y * self.up), -self.fwd, 'black')
                   for x, y in ((-.08, .15), (.08, .15), (.08, .8), (-.08, .8))]
            self.mesh.quad(*ids, -self.fwd)
        self.knob_mounts.append((start, len(self.mesh.P), mount.mesh.P))

    def build_vent(self, vent):
        start = self.mesh.tris()
        super().build_vent(vent)
        if self.mesh.tris() == start:
            raise ValueError('Measured vent has no supporting dashboard surface')
        triangles = self.mesh_tris(self.mesh, start)
        self.info['vents'].append(dict(centre=triangles.mean((0,1)), picture=vent['c'],
                                       faces=[start, self.mesh.tris()]))

    def build_door_cards(self):
        # The upholstered door runs from behind the dashboard to the seats.
        # Build after the fascia, including any mirrored vent on its end.
        pass

    def window_edges(self):
        """Find the oblique seams between the windscreen and side glazing."""
        glass, normals, screen = self.car.glass_info()
        corners = {}
        for side in (-1, 1):
            edges = {}
            for pane, n in zip(glass, normals):
                for a, b in zip(pane, np.roll(pane, 1, axis=0)):
                    if min(a[0] * side, b[0] * side) <= 0 or max(a[2], b[2]) >= self.E[2]:
                        continue
                    if abs(a[1] - b[1]) < .4 * np.ptp(glass[screen, :, 1]):
                        continue
                    edge = tuple(sorted((tuple(a), tuple(b)), key=lambda p: p[1]))
                    edges.setdefault(edge, []).append(n)
            choices = [e for e, ns in edges.items() if len(ns) == 2]
            if not choices:
                raise ValueError('Missing windscreen side seam')
            if self.single:
                # The narrow canopy has a separate side strut. Pick the
                # crease at the edge of the forward-facing glazing.
                edge = min(choices, key=lambda e: float(edges[e][0] @ edges[e][1]))
            else:
                edge = max(choices, key=lambda e: e[0][0] * side)
            corners[side] = (*np.array(edge), self.c3.nrm(np.sum(edges[edge], axis=0)))
        return corners

    def pillar(self, mesh, side, anchors):
        """A soft padded return over the glass seam, with welt and rubber lips."""
        c3 = self.c3
        foot, top, out = anchors
        rise = c3.nrm(top - foot)
        across = c3.nrm(np.cross(rise, out)) * side
        shape = [(-1., .0), (-.95, .20), (-.86, .28), (-.79, .22),
                 (-.74, .40), (-.58, .50), (.10, .53), (.65, .49),
                 (.81, .39), (.86, .24), (.94, .24), (1., .0)]
        rows = []
        for t in (0., .08, .35, .68, .94, 1., 1.035):
            p = (1 - t) * foot + t * top
            width = (.027 if self.single else .090) * (.79 + .38 * min(t, 1.))
            row = []
            for j, (u, depth) in enumerate(shape):
                du, dd = np.subtract(shape[min(j + 1, len(shape)-1)], shape[max(0, j-1)])
                normal = c3.nrm(across * -dd - out * du)
                color = self.rubber if abs(u) >= .82 else self.ck.wall * (.83 if j == 3 else 1.)
                bias = -.35 if self.single else .15 + .24 * min(t, 1.)**3
                q = p + across * (width * (u - bias)) - out * (.033 + width * depth)
                row.append(mesh.vert(q, normal, color, bake=2, gloss=.11))
            rows.append(row)
        for a, b in zip(rows, rows[1:]):
            for j in range(len(a)-1):
                mesh.quad(a[j], a[j+1], b[j+1], b[j], mesh.N[a[j]])
        if not self.single:
            # Turn the welt into the header at the top corner. The glass
            # seam and the upper side rail seldom meet at a right angle.
            inside = np.array((-side, 0., 0.))
            join = top + inside*.026 + (0., -.036, .13)
            corner = mesh.vert(join, inside, self.ck.head*.64)
            for a,b in zip(rows[-1], rows[-1][1:]):
                mesh.tri(a, b, corner, self.E - join)
        for i, thickness, color in ((1, .003, self.ck.wall*.7), (5, .0016, self.ck.wall*1.35)):
            c3.tube(mesh, [mesh.P[r[i]] for r in rows], [thickness]*len(rows), color, sides=6, up=out)

    def quarter_light(self, mesh, side, anchors):
        """Trace a narrow opening divider from opaque runs on the glazing.

        A fixed quarter light has a second internal strip between the main
        pillar and the seat. Its low-resolution mask is a staircase. Fit the
        centre and width over multiple heights before making a smooth trim.
        """
        if self.single:
            return False
        foot, top, _ = anchors
        pattern = self.car.pattern
        trim = self.car.T[((pattern >> 29) == 7) & ((pattern & 255) != 0)]
        trim = trim[(trim[:, :, 0] * side > 0).all(axis=1)]
        samples = []
        for fraction in np.linspace(.18, .62, 8):
            x, y, z = (1 - fraction)*foot + fraction*top
            a = trim[(trim[:, :, 1].min(1) <= y) & (trim[:, :, 1].max(1) > y)]
            b = np.roll(a, 1, axis=1)
            mask = (a[:, :, 1] > y) != (b[:, :, 1] > y)
            a, b = a[mask], b[mask]
            cuts = a + (b - a) * ((y - a[:, 1]) / (b[:, 1] - a[:, 1]))[:, None]
            spans = []
            for pair in sorted(cuts.reshape(-1, 2, 3), key=lambda p: p[:, 2].min()):
                lo, hi = sorted(pair, key=lambda p: p[2])
                if spans and lo[2] <= spans[-1][1][2] + .012:
                    if hi[2] > spans[-1][1][2]:
                        spans[-1][1] = hi
                else:
                    spans.append([lo, hi])
            for lo, hi in spans:
                width = hi[2] - lo[2]
                if lo[2] > z + .10 and hi[2] < self.E[2] - .12 and .025 < width < .19:
                    p = (lo + hi) / 2
                    samples.append((fraction, p[0], p[2], width))
                    break
        if len(samples) < 5:
            return False
        t, x, z, width = np.asarray(samples).T
        basis = np.stack((np.ones_like(t), t), axis=1)
        fit = np.linalg.lstsq(basis, np.stack((x, z), axis=1), rcond=None)[0]
        if np.max(np.linalg.norm(basis @ fit - np.stack((x, z), axis=1), axis=1)) > .042:
            return False
        radius = .5 * np.quantile(width, .9)
        rows = []
        for t in (0., .24, .52, .78, 1.):
            x, z = np.array((1., t)) @ fit
            y = foot[1] + t*(top[1] - foot[1])
            row = []
            for u, d in ((-1., 0.), (-.94,.014), (-.72,.019), (-.58,.016),
                         (-.46,.026), (.48,.026), (.74,.021), (.94,.014), (1.,0.)):
                # The back lip covers the steps of the adjacent side pane.
                edge = radius + (.024 if u > 0 else .013)
                ray = np.array((x, y, z + u*edge)) - self.E
                # Preserve the measured outline as the padding thickens.
                p = self.E + ray*(.96 - d/np.linalg.norm(ray))
                col = self.rubber if abs(u) > .7 else self.ck.wall * .8
                row.append(mesh.vert(p, (-side, 0., u), col, bake=2, gloss=.11))
            rows.append(row)
        for a,b in zip(rows, rows[1:]):
            for j in range(len(a)-1):
                mesh.quad(a[j], a[j+1], b[j+1], b[j], (-side, 0., 0.))
        # The divider ends in a shallow cant rail. Span the upper edge
        # of the fixed pane without filling the open glass beneath it.
        rows = []
        for u in (-.04, .12, .48, .82, 1.07):
            row = []
            for t, depth, shade in ((.755,.010,.38), (.755,.017,.45),
                                    (.77,.023,.77), (.80,.032,.91),
                                    (.92,.033,.97), (1.,.026,1.)):
                f = t + (1.-t)*u*.5
                x, z = np.array((1., f)) @ fit
                y = foot[1] + f*(top[1] - foot[1])
                p = (1.-u) * np.array((x,y,z)) + u*((1.-f)*foot + f*top)
                ray = p - self.E
                p = self.E + ray*(.96 - depth/np.linalg.norm(ray))
                row.append(mesh.vert(p, (-side,-.5,0.), self.ck.head*shade))
            rows.append(row)
        for a,b in zip(rows, rows[1:]):
            for j in range(len(a)-1):
                mesh.quad(a[j], a[j+1], b[j+1], b[j], (-side,0.,0.))
        return True

    def windscreen_edges(self, mesh, header):
        """Close the recesses where the glass meets the roof and the cowl."""
        c3, car, eye = self.c3, self.car, self.E
        # The upper stripe can be several rows of opaque trim followed by a
        # detached edge. Follow its lowest sightline across the centre pane.
        trim = car.T[((car.pattern >> 29) == 7) & ((car.pattern & 255) != 0)]
        span = trim[(trim[:, :, 0].min(1) <= 0.) & (trim[:, :, 0].max(1) >= 0.)]
        pts = span.reshape(-1, 3)
        band = pts[(pts[:, 1] > eye[1]+.015) & (pts[:, 2] < eye[2])]
        if len(band):
            angle = (band[:, 1] - eye[1]) / (eye[2] - band[:, 2])
            edge = band[np.argmin(angle)]
            slope = np.min(angle)
            rows = []
            for side, p in zip((-1, 1), header):
                z = min(edge[2] + .013, p[2] - .032)
                lower = min(eye[1] + (eye[2] - z)*slope - .009, p[1] - .006)
                row = []
                for dz, v in ((.012,0.), (.010,.66), (.006,1.), (-.005,1.), (-.01,.50)):
                    q = p + (side*.022, (lower-p[1])*v, dz + (z-p[2])*min(1., v*1.3))
                    color = self.ck.head*.65 if v < 1 else self.rubber
                    row.append(mesh.vert(q, (0., -1., v), color))
                rows.append(row)
            a, b = rows
            for j in range(len(a)-1):
                mesh.quad(a[j], b[j], b[j+1], a[j+1], mesh.N[a[j]])

        # Join the front edge of the loft to the screen. The far end of
        # each strip is tucked into the rubber at the base of the glazing.
        glass, _, screen = car.glass_info()
        pts = glass[screen].reshape(-1, 3)
        sill = pts[pts[:,1] < pts[:,1].min() + .30*np.ptp(pts[:,1])]
        sill = np.unique(np.vstack((sill, [p[0] for p in self.corners.values()])), axis=0)
        rows = []
        for x, profile in zip(self.stations, self.profiles):
            a = profile[0][1][1]
            y, z = [np.interp(x, sill[:,0], sill[:,j]) for j in (1, 2)]
            wall = np.array((np.clip(x, sill[0,0], sill[-1,0]), y, z))
            row = []
            for offset, up, level in ((.075, .011, .45), (.13, .023, .69),
                                      (.15, .024, .97), (.17, .013, .59)):
                q = wall + (0., up, offset)
                row.append(mesh.vert(q, (0., 1., 0.), self.rubber*level))
            row.append(mesh.vert(a, (0., 1., 0.), self.rubber*.85))
            rows.append(row)
        for a,b in zip(rows, rows[1:]):
            for j in range(len(a)-1):
                mesh.quad(a[j], b[j], b[j+1], a[j+1], (0.,1.,0.))

    def shell(self):
        c3, car, eye = self.c3, self.car, self.E
        mesh = c3.Mesh()
        self.corners = self.window_edges()
        for side, anchors in self.corners.items():
            self.pillar(mesh, side, anchors)
            if self.quarter_light(mesh, side, anchors):
                self.info.setdefault('quarter_lights', []).append(side)

        # The roof can be pitched or strongly curved. Line only the opaque
        # panels between the front and back edges of the actual canopy.
        glass = car.T[car.glass]
        centre = car.T.mean(1)
        high = centre[:, 1] > eye[1] + .04
        high &= (centre[:, 2] >= glass[:, :, 2].min()) & (centre[:, 2] <= glass[:, :, 2].max())
        roofline = glass[:, :, 1].max()
        canopy = glass[glass[:, :, 1] > roofline - .10]
        high &= (centre[:, 2] <= canopy[:, 2].max()) & (centre[:, 1] <= roofline + .035)
        high &= abs(centre[:, 0]) < np.abs(glass[:, :, 0]).max()
        roof = ~car.glass & high & (car.pattern >> 29 < 6) & (car.Nf[:, 1] > .25)
        for tri, normal in zip(car.T[roof], car.Nf[roof]):
            ids = [mesh.vert(p - (0., .022, 0.), -normal, self.ck.head) for p in tri]
            mesh.tri(*ids, -normal)
        if not self.single:
            header = []
            for side, (_, top, _) in self.corners.items():
                a = top + (-side*.023, -.036, .015)
                header.append(a)
                side_panes = glass[car.Nf[car.glass, 0]*side > .45]
                verts = side_panes.reshape(-1, 3)
                upper = verts[verts[:, 1] > top[1] - .095]
                b = upper[upper[:, 2].argmax()] + (-side*.030, -.036, -.024)
                if b[2] > a[2] + .10:
                    c3.tube(mesh, [a, b], [.023, .022], self.ck.head*.78, sides=12)
                    c3.tube(mesh, [a - (0., .022, 0.), b - (0., .022, 0.)], [.006]*2, self.rubber)
            c3.tube(mesh, header, [.021]*2, self.ck.head*.73, sides=12, flat=1.65)
            self.windscreen_edges(mesh, header)
        # A continuous carpet under the foot pads and seat rails. Near the
        # wheel arches follow the actual floor rather than crossing a well.
        rows = []
        for dz in np.linspace(-1.21, .5, 14):
            z = eye[2] + dz
            origin = np.array((0., self.ck.floor_y + .04, z))
            t, _ = c3.ray_tris(np.tile(origin, (2,1)), np.array(((1.,0.,0.), (-1.,0.,0.))), car.T)
            width = abs(eye[0]) + .29
            line = np.linspace(min(t[0] - .082, width), -min(t[1] - .082, width), 9)
            row = []
            for x in line:
                y = max(self.ck.floor_y, c3.floor_below(car, x, z, self.ck.floor_y + .18) + .025)
                row.append(mesh.vert((x,y,z), (0.,1.,0.), self.hide*.36))
            rows.append(row)
        for a,b in zip(rows, rows[1:]):
            for j in range(len(a)-1):
                mesh.quad(a[j], a[j+1], b[j+1], b[j], (0.,1.,0.))
        self.info['lining_moves'] = self.line_inside(mesh, (0., eye[1]-.28, eye[2]), .035)
        self.ck.info['shell_source_faces'] = int(roof.sum())
        self.ck.info['shell_tris'] = mesh.tris()
        return mesh

    def seat(self, mesh, x):
        """Reclined bucket, contoured centre insert and double welt."""
        c3, ck, hide = self.c3, self.ck, self.hide
        ck.seat(mesh, x, hide * .84, hide * .68)
        tilt = math.radians(22.)
        up = np.array((0., math.cos(tilt), math.sin(tilt)))
        fore = np.array((0., math.sin(tilt), -math.cos(tilt)))
        centre = np.array((x, self.E[1] - .74, self.E[2] + .045))
        rot = np.array([(1., 0., 0.), up, -fore])
        rolls = []
        # Sewn transverse panels shaped around the lumbar and shoulder pads.
        for h, width, pad in ((.035, .126, .04), (.105, .144, .059), (.23, .144, .057),
                              (.39, .142, .052), (.52, .128, .054), (.57, .111, .041)):
            row = []
            for t in np.linspace(-1., 1., 31):
                phase = (1 + t) * 5 * math.pi
                crest = .5 - .5 * math.cos(phase)
                p = centre + (width*t, 0., 0.) + up*h + fore*(pad + .007*crest)
                n = fore - (.40 * math.sin(phase), 0., 0.)
                row.append(mesh.vert(p, n, hide*(.68 + .28*crest), bake=2, gloss=.11))
            rolls.append(row)
        for a, b in zip(rolls, rolls[1:]):
            for j in range(len(a)-1):
                mesh.quad(a[j], a[j+1], b[j+1], b[j], fore)
        for side in (-1, 1):
            line = [mesh.P[r[0 if side < 0 else -1]] for r in rolls]
            c3.tube(mesh, line, [.005]*len(line), self.piping*.85, sides=7, up=fore)
            for a, b in zip(line, line[1:]):
                n = (side, 0., 0.)
                ids = [mesh.vert(p, n, hide*.61) for p in (a, b, b-fore*.038, a-fore*.038)]
                mesh.quad(*ids, n)
            # Padded shoulder bolsters, turned away from the torso.
            shoulder = centre + up*.36 + fore*.026 + (.175*side, 0., 0.)
            c3.superellipsoid(mesh, shoulder, (.045, .235, .076), hide, rot, .52, .47, 14, 8)
            edge = [shoulder + up*h + fore*f for h, f in ((-.2, .055), (-.11, .073),
                                                          (.075, .076), (.19, .061))]
            c3.tube(mesh, edge, [.003]*len(edge), self.piping, sides=6, up=fore)
        inset = centre + up*.739 + fore*.037
        c3.superellipsoid(mesh, inset, (.10, .075, .016), hide, rot, .45, .45, 16, 8)
        head = [inset + up*.04 + (v, 0., 0.) + fore*.015 for v in (-.08, .08)]
        c3.tube(mesh, head, [.0025]*2, self.piping, sides=6, up=fore)

    def seal_return(self, mesh, edge, side, rubber):
        """Continue the glass channel forward over the end of the dashboard."""
        foot, top, out = self.corners[side]
        inward = np.array((-side, 0., 0.))
        # Taper the return into the foot of the pillar, under the cowl.
        rail = edge[1:6,:3]
        tip = foot + .118*(top - foot) - .054*out
        tip[0] = side * min(abs(tip[0]), abs(rail[0,0]))
        rows = []
        for u in (0., .07, .15, .29, .45, .62, .78, .875):
            line = rail + (tip-rail[2])*u
            row = []
            for j, p in enumerate(line):
                n = inward + (0., 1. if j>1 else .08, 0.)
                row.append(mesh.vert(p, n, edge[j+1,3:], bake=2, ts=RUBBER))
            # A triangular end moulding closes the underside of the
            # narrow strip at the front of the padded section.
            drop = .001 + .025*max(0., 1. - u/.29)**1.4
            q = line[-1] + inward*.003 - (0., drop, 0.)
            row.append(mesh.vert(q, inward, rubber*.84, bake=2, ts=RUBBER))
            rows.append(row)
        for a,b in zip(rows, rows[1:]):
            for j in range(len(a)-1):
                mesh.quad(a[j], a[j+1], b[j+1], b[j], mesh.N[a[j]])

    def side_panel(self, mesh, side):
        """Join the outer fascia to a padded belt and a sealed window edge."""
        c3, eye = self.c3, self.E
        foot = self.corners[side][0]
        lip_y, lip_z = self.lip(abs(self.stations[0 if side > 0 else -1]))
        bottom = self.ck.floor_y + .032
        belt = np.clip(max(foot[1] + .046, min(eye[1] - .119, lip_y + .026)),
                       eye[1] - .158, eye[1] - .062)
        front, end = max(foot[2], lip_z + .027), eye[2] + .4
        # The leading corner fits just outboard of the silhouette of the
        # vents and controls. The rest falls away towards the seat bolster.
        lo, hi = self.info['ranges']['details']
        ids = np.unique(self.mesh.T[lo:hi]).astype(int)
        for start, stop, _ in self.knob_mounts:
            ids = ids[(ids < start) | (ids >= stop)]
        details = np.asarray(self.mesh.P)[ids]
        if self.knob_mounts:
            details = np.concatenate([details] + [np.asarray(p) for _, _, p in self.knob_mounts])
        slope, upper = .56, 0.
        if len(details) and side * eye[0] > 0:
            outer = details[side * (details[:,0] - eye[0]) > .12]
            if len(outer):
                tangent = side * (outer[:,0] - eye[0]) / (eye[2] - outer[:,2])
                slope = max(slope, tangent.max())
                front = max(front, outer[:,2].max() + .009)
                # Round the shoulder into the fascia only above the outer
                # controls. Central telltales do not constrain this corner.
                rim = outer[tangent >= .84*tangent.max()]
                upper = ((eye[1] - rim[:,1]) / (eye[2] - rim[:,2])).min()
        if front > eye[2] - .18 or belt - bottom <= .51:
            raise ValueError('Insufficient side trim clearance')
        inward = np.array((-side, 0., 0.))
        # Sample the side at each section. The lower inner wall and top
        # rubber need different depths, particularly near the glass rake.
        level = np.array((-.021, .002, .046, .075, .096, .112, .137, .16, .183,
                          .21, .235, .27, .33, .42, .51, belt-bottom))
        def section(z):
            ys = belt - level
            o = np.stack((np.zeros_like(ys), ys, np.full_like(ys, z)), axis=1)
            t, _ = c3.ray_tris(o, np.broadcast_to(-inward, o.shape), self.car.T)
            if not np.isfinite(t).all():
                raise ValueError('Open side panel')
            return t

        limit = section(front)[0] - .080
        front = max(front, eye[2] - (limit - abs(eye[0]) - .013) / slope)
        if front > eye[2] - .18:
            raise ValueError('Insufficient clearance at the front of the door')
        self.info.setdefault('door_front', []).append(float(front))
        us = np.array((0., .012, .032, .065, .11, .16, .20, .25, .30, .36,
                       .40, .46, .52, .58, .64, .70, .76, .82, .88, .94, .97, 1.))
        zs = front + (end - front)*us
        span = np.array([section(z) for z in zs])
        seat = abs(eye[0])
        seal = np.minimum(span[:, 0] - .021, seat + .633)
        # Keep the weatherstrip continuous across the side vent window.
        for sweep in (seal, seal[::-1]):
            for i in range(1,len(sweep)):
                sweep[i] = min(sweep[i], sweep[i-1] + .009)
        corner = seat + max(.353, slope*(eye[2] - front) + .007)
        # Flare away progressively under the belt, leaving a hollow for
        # the driver's elbow and the full travel of the steering grips.
        flare = np.clip((zs - (eye[2] - .45)) / .216, 0., 1.)
        flare = flare*flare*(3. - 2.*flare)
        room = span - .033 - np.where((level > .13) & (level < .235), .021, 0.)
        shoulder = np.minimum(seal - .063, corner + flare*(seat + .49 - corner))
        if np.any(shoulder < seat + .258):
            raise ValueError('Narrow door opening')
        deep = corner + flare*(seat + .608 - corner)
        deep = np.maximum(deep, seat + .425)
        # Across the cabin, the padded edge can hide the far vent despite
        # clearing its grille. Set back the passenger return just enough
        # to leave the same clearance as on the driver's side.
        setback = 0.
        if len(details) and side * eye[0] < 0:
            outer = details[(side * details[:,0] > 0) & (details[:,2] < eye[2])]
            if len(outer):
                tangent = (side * (outer[:,0] - eye[0]) / (eye[2] - outer[:,2])).max()
                space = shoulder[0] - side*eye[0] - .013
                setback = max(0., eye[2] - front - space / tangent)
                if setback >= .17*(end - front):
                    raise ValueError('Insufficient clearance at the passenger door')

        def point(u, drop, depth=0.):
            a = np.interp(u, us, shoulder)
            b = np.interp(u, us, deep)
            t = np.clip((drop - .055)/.13, 0., 1.)
            limit = np.interp(drop, level, [np.interp(u, us, row) for row in room.T])
            x = min(limit, a + (b-a)*t) - depth
            z = front + (end - front)*u
            bend = max(0., 1. - u/.17)
            if setback and bend and x < np.interp(u, us, seal) - .025:
                # Keep the weatherstrip and lower pocket fixed.
                band = np.clip((drop - .002)/.018, 0., 1.) * np.clip((.27 - drop)/.06, 0., 1.)
                z += setback*bend*band
            above = upper*(eye[2] - z) - (eye[1] - belt + drop)
            z -= .036*bend*np.clip((above - .009)/.026, 0., 1.)
            z += .066*bend*np.clip((drop-.193)/.115, 0., 1.)
            return np.array((side*x, belt - drop, z))
        base = self.hide*.72 + self.ck.wall*.35
        pad = np.minimum(self.hide*1.12 + self.ck.head*.25, 205.)
        edge = np.minimum(pad*1.22 + 12., 230.)
        rubber = self.rubber*.85 + 9.
        # A continuous cross section from the glass wiper lip over the
        # padded roll, across a pinched seam and into the lower pocket.
        grid = []
        for u, outer, inner in zip(us, seal, shoulder):
            back = inner - outer
            roll = min(1., u/.055, (1.-u)/.055)
            taper = (.5 + .5*math.cos(math.pi*roll))*.009
            cross = [(back, .024, rubber*.57), (back, -.007, rubber*.89),
                     (back+.006, -.013, rubber*1.2), (back+.018, -.013, rubber),
                     (back+.025, -.007, rubber*.76), (back+.029, .001, rubber*.61),
                     (back+.033, .002, base*.61), (-.019-taper, .003, base*.83),
                     (-.012-taper, .005, pad*.94), (-.004-taper, .010, pad),
                     (.002-taper, .021, pad), (.004-taper, .036, pad*.98),
                     (.004-taper, .052, pad*.95), (.001-taper, .059, pad*.82),
                     (-.006-taper, .062, base*.47), (-.006-taper, .065, base*.43),
                     (.001-taper, .069, base*.82), (.003-taper, .087, base),
                     (.003-taper, .113, base*.98), (.003-taper, .143, base*.96),
                     (.003-taper, .165, base*.93), (.0-taper, .21, base*.74),
                     (-.006-taper, .27, base*.68), (-.004-taper, .33, base*.58), (.003-taper, .45, base*.57),
                     (.006, belt-bottom, base*.53)]
            grid.append([(*point(u, drop, depth), *colour) for depth,drop,colour in cross])
        g = np.asarray(grid)
        along, down = np.gradient(g[:,:,:3], axis=(0,1))
        normal = np.cross(along, down) * -side
        for start, stop, role in ((0,6,RUBBER), (6,16,LEATHER), (16,21,TEXTILE),
                                  (21,g.shape[1]-1,PLASTIC)):
            rows = []
            for line, norm in zip(g,normal):
                row = [mesh.vert(line[j,:3], norm[j], line[j,3:], bake=2, gloss=.11, ts=role)
                       for j in range(start,stop+1)]
                rows.append(row)
            for a,b in zip(rows, rows[1:]):
                for j in range(len(a)-1):
                    mesh.quad(a[j], a[j+1], b[j+1], b[j], mesh.N[a[j]])
        for i in (0,-1):
            direction = (0.,0.,-1. if i == 0 else 1.)
            row = [mesh.vert(p[:3], direction, base*.62, ts=PLASTIC) for p in g[i]]
            spine = [mesh.vert(v[:3]-inward*.009, direction, base*.55, ts=PLASTIC) for v in g[i,6:]]
            for j,(a,b) in enumerate(zip(spine,spine[1:])):
                mesh.quad(a, row[j+6], row[j+7], b, direction)
            for j in range(1,6):
                mesh.tri(row[0], row[j], row[j+1], direction)

        if 'dash_body' in self.info['ranges']:
            self.seal_return(mesh, g[0], side, rubber)

        def tube(role, path, radii, colour, **options):
            start = len(mesh.P)
            c3.tube(mesh, path, radii, colour, **options)
            mesh.TS[start:] = [role]*(len(mesh.P)-start)

        # The return seam catches light on both sides of the rolled edge.
        for drop, depth, colour, radius in ((.045, .004, base*.64, .0014),
                                            (.048, .004, edge, .001),
                                            (.055, .002, edge*.9, .0009)):
            seam = [point(u,drop,depth) for u in us[2:-2]]
            tube(TEXTILE, seam, [radius]*len(seam), colour, sides=5)
        # A cushioned rest narrows into the front return. The raised pull
        # below it leaves an opening between the grip and the door card.
        line = [point(u,.186,d) for u,d in ((.05,-.012),(.073,.008),(.14,.02),(.22,.024),
                (.28,.024),(.33,.024),(.37,.024),(.44,.024),(.50,.024),(.60,.024),
                (.72,.024),(.82,.024),(.88,.02),(.925,-.012))]
        first = len(mesh.P)
        tube(LEATHER, line, [.007,.019]+[.026]*11+[.009], pad, sides=16, flat=1.56)
        # A steeply raked window can turn in above the rest's centreline.
        # Fit the hidden outer arc at its own height, leaving the grip,
        # finished face and elbow space intact.
        pts = np.asarray(mesh.P[first:])
        origins = pts.copy()
        origins[:,0] = 0.
        wall, _ = c3.ray_tris(origins, np.broadcast_to(-inward, pts.shape), self.car.T)
        pts[:,0] = side * np.minimum(side*pts[:,0], wall-.018)
        mesh.P[first:] = list(pts)
        pull = [point(u,d,h) for u,d,h in ((.40,.201,.031),(.45,.249,.073),
                                          (.61,.249,.073),(.66,.201,.031))]
        tube(PLASTIC, pull, [.016,.014,.014,.016], base*.72, sides=12)
        self.release(mesh, side, point, base, rubber)

    def release(self, mesh, side, point, base, rubber):
        """A cambered release on a pivot inside a bevelled finger recess."""
        c3 = self.c3
        metal = self.ck.head*1.52
        inward = np.array((-side, 0., 0.))
        up = np.array((0., 1., 0.))
        # Fit the cup to the same padded surface as its opening. Each
        # rounded end of the bezel follows the curvature of the upholstery.
        def cup(a, h, depth):
            return point(.138 + a, .107 - h, depth + .007)

        def rim(du, height, depth, colour, role):
            ids = []
            for t in np.arange(32)*math.tau/32:
                c, s = math.cos(t), math.sin(t)
                a, h = np.sign(c)*abs(c)**.53, np.sign(s)*abs(s)**.53
                normal = inward + np.array((0., s*abs(s), c*abs(c)))*.52
                ids.append(mesh.vert(cup(du*a,height*h,depth), normal, colour,
                                     ts=role, bake=2, gloss=.1))
            return ids

        lip = [rim(*row, PLASTIC) for row in ((.076,.034,-.006,base*.69),
                (.075,.033,.007,base*.87),(.070,.031,.013,base),
                (.064,.026,.014,base*.8),(.061,.024,.012,rubber),
                (.056,.021,.005,rubber*.48))]
        # Derive normals on the actual curved lip. Both returns are
        # visible at a grazing angle, so the inner bevel faces the cup.
        points = np.asarray(mesh.P)[np.asarray(lip)]
        along = np.roll(points, -1, axis=1) - np.roll(points, 1, axis=1)
        normals = c3.nrm(np.cross(along, np.gradient(points, axis=0))*side)
        for row, values in zip(lip, normals):
            for index, n in zip(row, values):
                mesh.N[index] = n
        for a,b in zip(lip,lip[1:]):
            for j in range(len(a)):
                if side > 0:
                    mesh.quad(a[j-1], a[j], b[j], b[j-1])
                else:
                    mesh.quad(a[j], a[j-1], b[j-1], b[j])
        centre = mesh.vert(cup(0.,0.,.005), inward, rubber*.48, ts=PLASTIC)
        for j,k in enumerate(lip[-1]):
            mesh.tri(centre, lip[-1][j-1], k, inward)
        # A satin blade rolls down from its knuckle, with a bright top
        # facet and a darker return that remains legible from the seat.
        rows = []
        for a,h,d,r in ((-.055,.001,.010,.008),(-.049,.005,.017,.011),
                        (-.037,.007,.022,.009),(-.012,.006,.023,.007),
                        (.032,.005,.020,.006),(.046,.005,.017,.005),
                        (.049,.004,.014,.003)):
            row = []
            for q in np.arange(10)*math.tau/10:
                c,s = math.cos(q), math.sin(q)
                p = cup(a,h,d) + up*r*c + inward*r*s*.7
                colour = metal*(.73 + .18*c + .09*s)
                row.append(mesh.vert(p, up*c + inward*s, colour, ts=SATIN, bake=2, gloss=.36))
            rows.append(row)
        for a,b in zip(rows,rows[1:]):
            for j in range(len(a)):
                mesh.quad(a[j-1], a[j], b[j], b[j-1], mesh.N[a[j]])
        for row,sign in ((rows[0],-1.),(rows[-1],1.)):
            for j in range(1,len(row)-1):
                mesh.tri(row[0], row[j], row[j+1], (0.,0.,sign))
        pivot = cup(-.047,.005,.028)
        start = len(mesh.P)
        c3.disc(mesh, pivot, inward, .006, metal*.42, sides=12)
        c3.disc(mesh, pivot + inward*.001, inward, .0039, metal*.91, sides=12)
        mesh.TS[start:] = [SATIN]*(len(mesh.P)-start)

    def door(self, mesh, side):
        """Fit a rolled top, ribbed insert and recessed pull to each door."""
        if not self.single:
            return self.side_panel(mesh, side)
        c3, ck = self.c3, self.ck
        foot, _, _ = self.corners[side]
        # At the outboard end keep even the raised vent and trim in front
        # of the panel. Compute the silhouette of the controls from the eye.
        end = self.E[2] + .36
        lip = self.lip(abs(self.stations[0 if side > 0 else -1]))[1]
        front = max(foot[2], lip + .055)
        inward = np.array((-side, 0., 0.))
        belt = min(self.E[1] - .18, foot[1] - .035)
        bottom = ck.floor_y + .04
        if belt - bottom < .28 or front > self.E[2] - .18:
            raise ValueError('Insufficient side trim clearance')
        if self.single:
            # The central seat sits in a narrow tub inside the side pods.
            belt = min(belt, self.E[1] - .235)
        # Work in the door's own longitudinal section. Interpolating the
        # same support grid keeps the armrest, pull and welt on the surface.
        def section(z):
            ys = np.linspace(bottom, belt + .026, 11)
            o = np.stack((np.zeros_like(ys), ys, np.full_like(ys, z)), axis=1)
            t, _ = c3.ray_tris(o, np.broadcast_to(-inward, o.shape), self.car.T)
            if not np.isfinite(t).all():
                raise ValueError('Open side panel')
            if self.single:
                t = np.minimum(t, abs(self.stations[0 if side > 0 else -1]) + .06)
            return t

        zs = np.linspace(front, end, 13)
        width = np.array([section(z) for z in zs])
        wall = np.min(width, axis=1) - .060
        if side*self.E[0] > 0:
            points = np.asarray(self.mesh.P)
            start, stop = self.info['ranges']['details']
            controls = points[np.unique(self.mesh.T[start:stop])]
            if len(controls):
                slope = side * (controls[:, 0] - self.E[0]) / (self.E[2] - controls[:, 2])
                tangent = slope.max()
                if tangent > .05:
                    required = self.E[2] - (wall.min() - abs(self.E[0]) - .067) / tangent
                    if required > front:
                        front = min(required, self.E[2] - .12)
                        zs = np.linspace(front, end, 13)
                        wall = np.min([section(z) for z in zs], axis=1) - .060
        self.info.setdefault('door_front', []).append(float(front))

        def point(u, v, depth):
            z = front + u * (end - front)
            return np.array((side*(np.interp(z, zs, wall) - depth), belt - (belt-bottom)*v, z))

        card = self.hide * .72
        profile = ((-.043, .035), (-.036, -.015), (-.008, -.022), (.01, .008),
                   (.012, .05), (.003, .095), (.004, .41), (.011, .44),
                   (.008, .62), (.012, .68), (.014, .96), (.004, 1.))
        rows = []
        for u in np.linspace(0., 1., len(zs)):
            row = []
            for j, (depth, drop) in enumerate(profile):
                da, db = np.subtract(profile[min(j+1,len(profile)-1)], profile[max(j-1,0)])
                n = inward * db * (belt-bottom) + (0., da, 0.)
                col = card * (1.14 if j < 5 else .83)
                row.append(mesh.vert(point(u, drop, depth), n, col, bake=2, gloss=.14))
            rows.append(row)
        for a, b in zip(rows, rows[1:]):
            for j in range(len(a)-1):
                mesh.quad(a[j], a[j+1], b[j+1], b[j], mesh.N[a[j]])
        for v, depth, radius, colour in ((-.012,-.024,.012,self.rubber),
                                         (.08,.012,.003,self.piping),(.42,.012,.006,card*.6)):
            line = [point(u, v, depth) for u in np.linspace(.01, .99, len(rows))]
            c3.tube(mesh, line, [radius]*len(line), colour, sides=8)
        ribs = []
        for v in (.105, .135, .37, .40):
            row = []
            for t in np.linspace(0., 1., 49):
                u = .04 + .92*t + (v-.2)*t*(1.-t)
                crest = .5 - .5*math.cos(24*math.pi*t)
                depth = .012 + .008*crest if .105 < v < .4 else .005
                n = inward + (0., .08, -.34*math.sin(24*math.pi*t))
                row.append(mesh.vert(point(u, v, depth), n, self.hide*(.77+.28*crest), bake=2, gloss=.09))
            ribs.append(row)
        for a, b in zip(ribs, ribs[1:]):
            for j in range(len(a)-1):
                mesh.quad(a[j], a[j+1], b[j+1], b[j], inward)
        line = [point(u, .61, .018) for u in np.linspace(.16, .86, 11)]
        c3.tube(mesh, line, [.018]+[.034]*9+[.018], card, sides=12, flat=1.6)
        pull = [point(u,v,d) for u,v,d in ((.28,.55,.016),(.32,.47,.074),(.55,.47,.074),(.59,.55,.016))]
        c3.tube(mesh, pull, [.019,.014,.014,.019], self.piping*.86, sides=12)
        for p in (pull[0],pull[-1]):
            c3.superellipsoid(mesh, p, (.016,.031,.034), self.rubber, nu=12)

    def interior(self):
        import fitted_mirrors
        mesh = self.c3.Mesh()
        c3, ck, eye = self.c3, self.ck, self.E
        floor = ck.floor_y
        for side in (-1, 1):
            start = mesh.tris()
            self.door(mesh, side)
            self.info.setdefault('door_tris', []).append([start, mesh.tris()])
        seats = [eye[0]] if self.single else [eye[0], -eye[0]]
        self.info['seat_centres'] = seats
        for x in seats:
            self.seat(mesh, x)
            carpet = np.array((x, floor + .009, eye[2] - .83))
            c3.superellipsoid(mesh, carpet, (.21, .009, .33), self.hide*.41, e1=.18, e2=.18, nu=16)
            if x == eye[0]:
                for z in np.linspace(-.11, .11, 12):
                    c3.box(mesh, carpet + (0., .01, z), (.16, .003, .008), self.rubber)
        if not self.single:
            h = max(.13, eye[1] - floor - .67)
            top = np.array((0., floor + h, eye[2] - .27))
            c3.superellipsoid(mesh, top - (0., h/2, 0.), (.136, h/2, .62), self.hide*.64,
                              e1=.21, e2=.24, nu=20, nv=10)
            c3.superellipsoid(mesh, top + (0., .024, .305), (.119, .051, .225), self.hide, nu=18)
            for x in (-.11, .11):
                c3.tube(mesh, [top + (x, .044, z) for z in (.12, .48)], [.003]*2, self.piping)
        mirror, report = fitted_mirrors.build_interior_mirror(self.c3, self.car, self.E)
        if mirror is not None:
            mesh.add(mirror)
        self.info['mirror'] = report
        self.ck.info['mirror'] = report['centre']
        return mesh
