"""Shadow-only, early-1990s supercar interior built in model-space metres.

The dashboard, recessed instruments, vents and console are independent solids,
not a relief of the original cockpit picture. Other vehicle builders are untouched.
"""
import math
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont


DARK = np.array((61., 63., 66.))
LEATHER = np.array((139., 108., 77.))
BLACK = np.array((12., 13., 15.))
METAL = np.array((136., 140., 145.))


def is_shadow_car(car):
    """Whether the cockpit's car is the Shadow, by the rule of repair_shadow.is_shadow: model 0, the body auto00 (Rally
    exports reuse the name), and four wheels where the user's own model of the car places them (car.source_pivots, read
    by tools/cockpit3d.py from the member the body was exported from): the same side, height and axle position, at the
    pivot or outboard of it (the reconstructed wheels steer about their tread centres). No pivots: not the Shadow."""
    pivots = getattr(car, 'source_pivots', None)
    if car.model != 0 or car.name.lower() != 'auto00' or len(car.wheels) != 4 or not pivots or len(pivots) != 4:
        return False
    def corner(point):
        return point[0] > 0, point[1], point[2]
    wheels = sorted((tuple(round(v * 256) for v in p['offset']) for p in car.wheels), key=corner)
    reference = sorted(pivots.values(), key=corner)
    return ([corner(w) for w in wheels] == [corner(p) for p in reference]
            and all(abs(w[0]) >= abs(p[0]) for w, p in zip(wheels, reference)))


def warning_strip(light, mask, gauges, lamps):
    """The dark recessed carrier between the instrument faces and the gear lenses."""
    from measured_details import ASPECT_Y, components
    left, right = sorted(gauges, key=lambda g: g['centre'][0])
    x0, x1 = [int(g['centre'][0]) for g in (left, right)]
    y0 = int(max(g['centre'][1] for g in gauges))
    y1 = int(min(lamp['c'][1] - lamp['r']/ASPECT_Y for lamp in lamps))
    area = light[y0:y1, x0:x1]
    matches = []
    for (a, b, c, d), blob in components((area < 5.) & mask[y0:y1, x0:x1], 12):
        if not (a and b and c < area.shape[1] and d < area.shape[0]):
            continue
        if c - a < .25 * (x1 - x0) or c - a < 3 * (d - b) or blob.mean() < .25:
            continue
        if a < (x1 - x0)/2 < c and np.ptp(area[b:d, a:c]) > 8:
            matches.append((x0+a, y0+b, x0+c, y0+d))
    if len(matches) != 1:
        raise ValueError('Ambiguous or missing instrument warning strip')
    return matches[0]


def matched_fasteners(light, bolts, axis):
    """An uneven bevel can mask one screw. Require its opposite's actual slot pattern."""
    out = list(bolts)
    for x, y in bolts:
        u, v = int(2*axis - x), int(y)
        if any(math.hypot(u-a, v-b) < 10 for a,b in out):
            continue
        if not (12 <= u < light.shape[1]-12 and 12 <= v < light.shape[0]-12 and 3 <= x < light.shape[1]-3):
            continue
        head = light[v-3:v+4, int(x)-3:int(x)+4]
        head = head - head.mean()
        candidates = np.lib.stride_tricks.sliding_window_view(light[v-7:v+8,u-12:u+13], head.shape)
        centred = candidates - candidates.mean(axis=(-1,-2), keepdims=True)
        scale = np.linalg.norm(centred,axis=(-1,-2)) * np.linalg.norm(head)
        score = (centred * head).sum(axis=(-1,-2)) / np.maximum(scale,1.)
        i,j = np.unravel_index(score.argmax(),score.shape)
        if score[i,j] >= .9:
            out.append((u+j-8.5,v+i-3.5))
    return out


def outlet_opening(rgb, mask, gauges):
    """Find the low oval with a bright lip on the inboard side of the panel."""
    from measured_details import components, ASPECT_Y
    gauge = max(gauges, key=lambda g: g['centre'][0])
    x,y = gauge['centre']
    radius = gauge['radius']
    left = int(x+1.6*radius)
    top, bottom = max(0,int(y-.8*radius)), int(y+.8*radius)
    light = rgb[top:bottom,left:].astype(float) @ [.3,.59,.11]
    valid = mask[top:bottom,left:]
    if not valid.any():
        raise ValueError('Missing outlet beside the instrument panel')
    threshold = np.percentile(light[valid], (50,75)).mean()
    openings = []
    for (a,b,c,d),body in components(valid & (light<threshold), 20):
        h,w = body.shape
        if not (a and b and c<light.shape[1] and d<len(light) and
                radius<w<2.8*radius and 1.6<w/(h*ASPECT_Y)<5. and .25<body.mean()<.85):
            continue
        # A rounded recess narrows at both ends. Measure the curved carrier
        # across the dark and light patches of the adjustment flap.
        upper = body.argmax(0)
        lower = h-1-body[::-1].argmax(0)
        span = lower-upper+1
        edge = max(w//8,1)
        if max(span[:edge].mean(),span[-edge:].mean()) >= .8*np.median(span[edge:-edge]):
            continue
        flap = light[b+h//4:d-h//4,a+w//4:c-w//4]
        if not valid[b:d,a:c].all() or (flap>=threshold+8).mean() < .05:
            continue
        slope = np.polyfit(np.arange(w),(upper+lower)*.5,1)[0]
        if abs(slope)<.4:
            openings.append(((left+(a+c)*.5, top+(b+d)*.5), w, h*ASPECT_Y, slope*ASPECT_Y))
    if len(openings)!=1:
        raise ValueError('Ambiguous or missing outlet beside the instrument panel')
    return openings[0]


def instrument_layout(art):
    """Measure the cluster on this sheet. Never substitute a hand-entered instrument layout."""
    from dash3d import measure_cluster, LAMP_GEAR
    from measured_details import measure_details
    gauges = art.measured_gauges
    if len(gauges) != 2 or {g['name'] for g in gauges} != {'speed','rpm'}:
        raise ValueError('Expected the two moving gauges')
    shape = measure_cluster(art.rgb,art.opaque,gauges)
    features = measure_details(art.rgb,art.mask,gauges,shape)
    lamps = features['lamps']
    if (not lamps or any(lamp['func'] != (LAMP_GEAR, i) for i,lamp in enumerate(lamps))
            or len(features['dials']) != 1):
        raise ValueError('Missing gear lenses or centre dial')
    centres = np.array([lamp['c'] for lamp in lamps])
    steps = np.diff(centres[:,0])
    axis = centres[:,0].mean()
    centre = np.mean([g['centre'][0] for g in gauges])
    if (len(steps) < 2 or np.ptp(steps) > .15*np.median(steps)
            or abs(centre-axis) > .25*np.median(steps)):
        raise ValueError('Incomplete gear lens row')
    light = art.rgb.astype(float) @ np.array([.3,.59,.11])
    bolts = matched_fasteners(light,features['bolts'],axis)
    if not bolts or any(not any(math.hypot(2*axis-x-u,y-v)<10 for u,v in bolts) for x,y in bolts):
        raise ValueError('Unpaired instrument fasteners')
    dials = [dict(name=g['name'],c=g['centre'],r=g['radius']) for g in gauges] + features['dials']
    return dict(dials=dials, lamps=lamps, bolts=bolts, outline=shape['outline'],
                strip=warning_strip(light,art.mask,gauges,lamps),
                outlet=outlet_opening(art.rgb,art.mask,gauges))


class ShadowInterior:
    @staticmethod
    def nominal_eye(spec):
        return np.array((spec['seat_x'], *spec['eye'])) + (0., .07, -.23)

    def __init__(self, cockpit):
        if not is_shadow_car(cockpit.car):
            raise ValueError('The bespoke interior is only for the Screamer 1995 Shadow')
        self.ck = cockpit
        self.c3 = sys.modules[type(cockpit).__module__]
        self.E = np.asarray(cockpit.E, float)
        self.layout = np.array((cockpit.spec['seat_x'], *cockpit.spec['eye']), dtype=float)
        self.dash_recess = .22
        self.dash_origin = self.layout + (0.,0.,-self.dash_recess)
        self.mesh, self.glow, self.cover = (self.c3.Mesh() for _ in range(3))
        self.lamps, self.dials = [], {}
        self.spec = dict(tint=(1., .84, .58), needle=(242, 242, 238), glow=.48, light=1.5, light_range=.9)
        self.info = {'design': 'shadow_1995_3d', 'reference': 'separate upright instrument pod and gated console'}
        self.normal = self.c3.nrm((0., .12, 1.))
        self.right = np.array((-1., 0., 0.))
        self.up = self.c3.nrm(np.cross(self.normal, self.right))
        if self.up[1] < 0:
            self.up = -self.up
        # Match the column to a full-size, slightly more upright driver.
        # Move the binnacle along the original sightlines so that the artwork
        # keeps its angular size. The dashboard, seat and eye remain fixed.
        self.arm_fit = (.212, -.190, .052, .36, .34)
        self.head_offset = np.array((0., .006, -.028))
        self.reference_wheel_offset = np.array((0., -.285, -.41))
        self.wheel_offset = self.reference_wheel_offset + (0., -.037, -.105)
        self.wheel_centre = self.E + self.wheel_offset
        self.wheel_radius = .185
        self.wheel_tilt = math.radians(22)
        self.axis = np.array((0., math.sin(self.wheel_tilt), math.cos(self.wheel_tilt)))
        self.upright = np.array((0., self.axis[2], -self.axis[1]))
        eye = self.nominal_eye(cockpit.spec)
        mount = self.dash_origin + (0., -.27, -.87)
        # Keep the pressed lip outside the moving gloves' swept ring.
        sweep = self.wheel_radius * abs(self.upright @ self.normal)
        margin = .055 + .040 + .018  # gloves, working gap and rolled edge
        self.cluster_scale = (self.wheel_offset @ self.normal - sweep - margin) / ((mount - eye) @ self.normal)
        self.cluster_centre = eye + (mount - eye)*self.cluster_scale
        self.column_gap = .040
        self.shaft_depth = .12*self.wheel_radius + self.column_gap
        self.column_length = self.shaft_depth + .016
        self.sections = {}
        self.dash_half_width = 1.12
        self.pod_half_width = .387

    def rounded(self, mesh, centre, half, colour, *, rotation=None, exponent=.25):
        return self.c3.superellipsoid(mesh, np.asarray(centre), half, colour,
                                     np.eye(3) if rotation is None else rotation,
                                     exponent, exponent, 24, 10)

    def face_point(self, centre, x, y, depth=0.):
        return centre + self.right * x + self.up * y + self.normal * depth

    def quad(self, mesh, points, normal, colour, **kwargs):
        ids = [mesh.vert(point, normal, colour, **kwargs) for point in points]
        mesh.quad(*ids, normal)

    def panel(self, mesh, centre, half, colour, normal=None, up=None):
        normal=self.normal if normal is None else normal
        up=self.up if up is None else up
        rotation = np.stack((self.right, up, normal))
        self.rounded(mesh, centre, half, colour, rotation=rotation)

    def circular_ring(self, mesh, centre, radius, depth, colour):
        n, right, up = self.normal, self.right, self.up
        rings = []
        for z in (0., -depth):
            rings.append([mesh.vert(centre + n*z + radius*(math.cos(a)*right + math.sin(a)*up),
                                    -(math.cos(a)*right + math.sin(a)*up), colour)
                          for a in np.linspace(0, 2*math.pi, 48, endpoint=False)])
        for i in range(48):
            j = (i+1) % 48
            mesh.quad(rings[0][i], rings[0][j], rings[1][j], rings[1][i],
                      -(np.asarray(mesh.P[rings[0][i]]) - centre))

    def textured_disc(self, mesh, centre, radius, texture, *, glow=False, lamp=False):
        n, right, up = self.normal, self.right, self.up
        base, size = self.ck.atlas.add(texture)
        pattern = self.c3.PATTERN_ALPHA | self.c3.PATTERN_SHADE if glow else self.c3.PATTERN_ATLAS
        if glow or lamp:
            pattern |= 2 << 8
        colour = (255, 215, 148) if glow else (255, 255, 255)
        middle = mesh.vert(centre, n, colour, (128., 128.), pattern, base, size, bake=False)
        ring = []
        for a in np.linspace(0, 2*math.pi, 48, endpoint=False):
            ring.append(mesh.vert(centre + radius*(math.cos(a)*right + math.sin(a)*up), n, colour,
                                  (128+127.5*math.cos(a),128-127.5*math.sin(a)), pattern, base, size, bake=False))
        for i in range(48):
            mesh.tri(middle, ring[i], ring[(i+1)%48], n)

    def lit_label(self, name, centre, width, height, text, tint=(255,215,148), normal=None, up=None):
        normal=self.normal if normal is None else normal
        up=self.up if up is None else up
        image=Image.new('RGBA',(128,32),(0,0,0,0))
        draw=ImageDraw.Draw(image)
        draw.text((64,16),text,font=ImageFont.load_default(size=17),anchor='mm',fill=(255,255,255,255))
        base,size=self.ck.atlas.add(np.asarray(image).copy())
        points=[np.asarray(centre)+self.right*x*width/2+up*y*height/2
                for x,y in ((-1,1),(1,1),(1,-1),(-1,-1))]
        for mesh,colour,layer in ((self.mesh,(165,169,160),0),(self.glow,tint,2)):
            ids=[mesh.vert(p,normal,colour,uv,6|0x4000|(layer<<8),base,size,bake=False)
                 for p,uv in zip(points,((0,0),(255,0),(255,255),(0,255)))]
            mesh.quad(*ids,normal)
        self.info.setdefault('backlit_controls',[]).append(name)
        self.info.setdefault('control_surfaces',{})[name]={'centre':np.asarray(centre).tolist(),'normal':np.asarray(normal).tolist()}

    def dial(self, feature, centre, radius, dial_hd):
        from dash3d import clean_dial
        c3, mesh, n = self.c3, self.mesh, self.normal
        name, art = feature['name'], self.ck.art
        moving = name in ('speed', 'rpm')
        depth = .012 if moving else .005
        lip = min(.0025, radius*.08)
        self.circular_ring(mesh, centre, radius, depth, BLACK)
        c3.torus(mesh, centre+n*.001, n, radius+lip, lip, (93, 98, 102), nu=48, nv=8, up_hint=self.up)
        face = centre - n*depth
        hd = dial_hd.get((self.ck.car.model,name)) if moving and dial_hd else None
        image, _ = clean_dial(art.rgb,art.mask,*feature['c'],feature['r'],hd=hd)
        self.textured_disc(mesh, face, radius, image)
        if moving:
            self.textured_disc(self.glow, face, radius, image, glow=True)
        c3.disc(self.cover, centre+n*.005, n, radius+.001, (255,255,255), sides=48, up_hint=self.up)
        self.dials[name] = dict(centre=face, normal=n, up=self.up, right=self.right, radius=radius)

    def gear_lens(self, feature, centre, radius):
        from dash3d import ASPECT_Y, crop_texture
        x,y = feature['c']
        r = feature['r']
        art = self.ck.art
        box = (x-r,y-r/ASPECT_Y,x+r,y+r/ASPECT_Y)
        lens = crop_texture(art.rgb,art.mask,box,64,64)
        self.bezel(centre,self.normal,self.up,[
            (radius+.003,-.002,BLACK,0.),
            (radius+.002,.002,METAL*.6,.36),
            (radius,.001,BLACK,0.),
            (radius,0.,None,0.)],24)
        self.textured_disc(self.mesh,centre,radius,lens)
        # Drive the actual lens artwork with the gearbox. Leave the dark
        # print on the panel when this gear is not selected.
        lit = lens.copy()
        gain = 230./max(1.,np.percentile(lens[:,:,:3],99))
        lit[:,:,:3] = np.clip(lens[:,:,:3]*gain,0,255)
        overlay = self.c3.Mesh()
        self.textured_disc(overlay,centre,radius,lit,lamp=True)
        self.lamps.append((feature['name'],*feature['func'],feature['emission'],overlay))

    def status_window(self, box, centre, width, height):
        from dash3d import crop_texture
        art = self.ck.art
        self.panel(self.mesh,centre,(width*.5+.003,height*.5+.002,.002),METAL*.55)
        self.panel(self.mesh,centre+self.normal*.001,(width*.5+.002,height*.5+.001,.002),BLACK)
        texture = crop_texture(art.rgb,art.mask,box,128,24)
        base,size = self.ck.atlas.add(texture)
        corners = []
        for u,v in ((0.,0.),(1.,0.),(1.,1.),(0.,1.)):
            p = self.face_point(centre,width*(u-.5),height*(.5-v),.0035)
            corners.append(self.mesh.vert(p,self.normal,(255,255,255),(255*u,255*v),
                                          self.c3.PATTERN_ATLAS,base,size,bake=False))
        self.mesh.quad(*corners,self.normal)

    def bezel(self, centre, normal, up, profile, sides):
        """Turn a radial profile around the face. The section runs from the outer seat inwards."""
        m = self.mesh
        right = self.c3.nrm(np.cross(normal, up))
        directions = [right*math.cos(a) + up*math.sin(a)
                      for a in np.linspace(0, 2*math.pi, sides, endpoint=False)]
        for (r0, z0, colour, gloss), (r1, z1, _, _) in zip(profile, profile[1:]):
            strip = []
            for radial in directions:
                n = (r0-r1)*normal + (z1-z0)*radial
                strip.append([m.vert(centre + radial*r + normal*z, n, colour, bake=2, gloss=gloss)
                              for r, z in ((r0, z0), (r1, z1))])
            for j, (a, b) in enumerate(strip):
                c, d = strip[(j+1) % sides]
                m.quad(a, b, d, c, m.N[a])

    def vent(self, centre, radius=.060, normal=None):
        c3, mesh = self.c3, self.mesh
        n=self.normal if normal is None else c3.nrm(normal)
        up=c3.nrm(np.cross(self.right,n))
        right=c3.nrm(np.cross(n,up))
        # Deep outer skirt keys into the curved pad. A satin adjusting ring
        # rolls over the rubber gasket to meet the dark internal sleeve.
        self.bezel(centre,n,up,[
            (radius+.016,-.024,BLACK*1.6,0.),
            (radius+.014,-.006,DARK*.85,.08),
            (radius+.008,.002,METAL*.79,.28),
            (radius+.004,.004,DARK*1.2,.15),
            (radius,.002,BLACK*1.3,0.),
            (radius,-.008,None,0.)],40)
        c3.disc(mesh,centre-n*.008,n,radius,BLACK,sides=40,up_hint=up)
        # Slanted blades reach just into the sleeve and share a thumb tab.
        for y in np.linspace(-radius*.72,radius*.72,6):
            span=math.sqrt(radius*radius-y*y)+.001
            lip=centre+up*y
            a,b=lip-right*span,lip+right*span
            back=up*.007-n*.007
            self.quad(mesh,[a,b,b+back,a+back],up+n,DARK*.82)
            self.quad(mesh,[a,b,b-up*.002,a-up*.002],n,DARK*1.43,bake=2,gloss=.18)
        frame=np.stack((right,up,n))
        c3.box(mesh,centre+n*.003,(.007,.014,.005),DARK,frame)
        for y in (-.006,0.,.006):
            c3.box(mesh,centre+n*.008+up*y,(.006,.001,.001),METAL*.77,frame)

    def inboard_outlet(self, surface_at, near, far):
        """Seat the outlet on the pad, clear of the wheel and neutral grip."""
        layout,local,scale = self.instrument_frame
        (x,y),w,h,slope = layout['outlet']
        eye = self.nominal_eye(self.ck.spec)
        target = self.face_point(self.cluster_centre,*local(x,y)) - eye
        # The picture has no steering wheel. Follow the outlet's sightline
        # sideways and climb the pad only far enough to clear the rim.
        angles = np.linspace(0,2*math.pi,48,endpoint=False)
        upright = np.array((0.,math.cos(self.wheel_tilt),-math.sin(self.wheel_tilt)))
        # Retain the original larger projected rim as the keep-out for the
        # padded outlet. The more distant grip fits inside that envelope.
        wheel = self.reference_wheel_offset + self.wheel_radius*(
            np.cos(angles)[:,None]*self.right + np.sin(angles)[:,None]*upright)
        clearance = self.wheel_radius*np.where(abs(np.sin(angles))<.25,.31,.14)
        for z in np.linspace(near,far,32,endpoint=False):
            surface,n = surface_at(eye[0]+target[0]*(z-eye[2])/target[2],z)
            centre = surface+n*.014
            ray = centre-eye
            if ray@n >= 0:
                continue
            # Project the two measured semiaxes into the local tangent
            # plane. Keep the recess depth perpendicular to that plane.
            axes = np.array([[-w,-w*slope,0.],[0.,h,0.]])*scale*.5*ray[2]/target[2]
            axes -= ((axes@n)/(ray@n))[:,None]*ray
            rim = np.column_stack((np.cos(angles),np.sin(angles))) @ axes
            if np.min(z+rim[:,2]) < far+.04:
                continue
            rays = self.c3.nrm(ray+rim)
            distance = np.linalg.norm(np.cross(rays[:,None,:],wheel[None,:,:]),axis=2)
            if (distance<clearance).any():
                continue
            up = self.c3.nrm(np.cross(self.right,n))
            right = self.c3.nrm(np.cross(n,up))
            radius = .076
            transform = np.stack((right,up,n)).T @ np.vstack((axes/radius,n))
            start = len(self.mesh.P)
            self.vent(centre,radius=radius-.016,normal=n)
            points = np.asarray(self.mesh.P[start:])-centre
            self.mesh.P[start:] = list(centre+points@transform)
            normals = np.asarray(self.mesh.N[start:]) @ np.linalg.inv(transform).T
            self.mesh.N[start:] = list(self.c3.nrm(normals))
            self.info['dash_mounts'].append(dict(surface=surface.tolist(),centre=centre.tolist(),
                normal=n.tolist(),outer_radius=np.linalg.norm(rim,axis=1).max(),axes=axes.tolist()))
            return
        raise ValueError('Insufficient steering clearance for the inboard outlet')

    def fascia_seam(self, edge, below, colour):
        """Welt and short raised stitches follow the break in the actual padded surface."""
        c3,m=self.c3,self.mesh
        a,b=edge
        axis=c3.nrm(b-a)
        down=c3.nrm(below-a)
        normal=c3.nrm(np.cross(axis,down))
        if normal[1]<0:normal=-normal
        c3.tube(m,[a,b],[.005]*2,colour*.43,sides=8,up=normal)
        inset=down*.012+normal*.001
        c3.tube(m,[a+inset,b+inset],[.0018]*2,colour*.57,sides=6,up=normal)
        # Seat each end in the groove, with the crown of the thread standing proud.
        pitch=.013
        for d in np.arange(.01,np.linalg.norm(b-a)-.01,pitch):
            p=a+inset+axis*d+normal*.0015
            rows=[(p+axis*x+normal*z) for x,z in ((-.004,0.),(0.,.0016),(.004,0.))]
            for lo,hi in zip(rows,rows[1:]):
                w=down*.001
                self.quad(m,[lo-w,lo+w,hi+w,hi-w],normal,colour*1.4,bake=2)

    def dashboard(self):
        c3, m, E = self.c3, self.mesh, self.dash_origin
        # A low transverse padded dash under the windscreen, with a separate pod.
        from dash3d import resample
        profile = resample(np.array([(.91,-1.55),(.91,-1.48),(.88,-1.12),(.68,-.88),
                                     (.64,-.70),(.58,-.67),(.47,-.73),(.47,-1.48)]),48,closed=True)
        profile[:,1] += E[2]
        leather=getattr(self.ck,'leather',None)
        if leather is None:leather=LEATHER
        vent_z,demister_z=E[2]-.99,E[2]-1.40
        # Return the underside towards the cabin below the screen ledge.
        # The lower edge ends behind the demister slots, clear of the wheelhouses.
        top=profile[:np.argmax(profile[:,1])]
        ledge=top[np.argmin(abs(top[:,1]-demister_z)),0]
        drop=np.clip((ledge-profile[:,0])/(ledge-profile[:,0].min()),0.,1.)
        forward=np.clip((vent_z-profile[:,1])/(vent_z-profile[:,1].min()),0.,1.)
        drop[:len(top)]=0.
        profile[:,1]+=forward*np.sqrt(drop)*(demister_z+.15-profile[:,1].min())
        # Place the upholstery break a little below the circular vent skirts.
        seam=int(np.argmin(np.abs(top[:,1]-(vent_z+.09))))
        lower=int(np.argmin(profile[:,0]))
        middle = profile.mean(axis=0)
        rows = []
        for x in (-self.dash_half_width,self.dash_half_width):
            row=[]
            for i,(y,z) in enumerate(profile):
                tangent=profile[(i+1)%len(profile)]-profile[(i-1)%len(profile)]
                normal=np.array((0.,tangent[1],-tangent[0]))
                if normal @ np.array((0.,y-middle[0],z-middle[1])) < 0:normal=-normal
                colour=leather if seam<=i<=lower else DARK
                row.append(m.vert((x,y,z),normal,colour,bake=2,gloss=.09 if seam<=i<=lower else .04))
            rows.append(row)
        for i in range(len(profile)):
            j=(i+1)%len(profile)
            a,b=rows[0][j],rows[1][j]
            if j==seam:
                # The two pads meet at a hard material boundary.
                a,b=[m.vert(m.P[v],m.N[v],DARK,bake=2) for v in (a,b)]
            m.quad(rows[0][i],rows[1][i],b,a,m.N[rows[0][i]])
        for side,row in zip((-1,1),rows):
            centre=m.vert((side*self.dash_half_width,*middle),(side,0,0),DARK)
            for i in range(len(row)):m.tri(centre,row[i],row[(i+1)%len(row)],(side,0,0))
        self.rounded(m,(0.,E[1]-.55,E[2]-.69),(1.10,.08,.08),leather,exponent=.20)
        # A slim lid on the lower passenger fascia, not a projecting glovebox block.
        front=E[2]-.607
        self.panel(m,(-.58,E[1]-.55,front),(.40,.055,.006),leather*.9,
                   normal=np.array((0.,0.,1.)),up=np.array((0.,1.,0.)))
        c3.tube(m,[np.array((-.98,E[1]-.495,front+.007)),np.array((-.18,E[1]-.495,front+.007))],
                [.0015,.0015],leather*.48,sides=6)
        self.rounded(m,(-.57,E[1]-.525,front+.011),(.040,.010,.004),(43,42,40),exponent=.15)
        support=np.array(m.P)[np.array(m.T)]
        def surface_at(x,z):
            origin=np.array((x,1.30,z))
            distance,face=c3.ray_tris(origin[None],np.array([[0.,-1.,0.]]),support)
            if not np.isfinite(distance[0]):raise ValueError('Dashboard component has no supporting surface')
            triangle=support[face[0]]
            normal=c3.nrm(np.cross(triangle[1]-triangle[0],triangle[2]-triangle[0]))
            if normal[1]<0:normal=-normal
            return origin-(0.,distance[0],0.),normal
        self.info['dash_mounts']=[]
        # Both end vents fit the narrower driver's bay. Reserve room for
        # the sleeve, its rolled lip and a strip of dash beyond the lip.
        inner = abs(self.cluster_centre[0]) + self.pod_half_width
        bay = self.dash_half_width - inner
        outer_radius = min(.076, bay*.295)
        end = self.dash_half_width - outer_radius - .011
        if outer_radius <= .03:
            raise ValueError('No room for the end vent beside the instrument pod')
        for x in (end,-end):
            surface,normal=surface_at(x,vent_z + .011)
            centre=surface+normal*.014
            self.vent(centre, radius=outer_radius-.016, normal=normal)
            self.info['dash_mounts'].append({'surface':surface.tolist(),'centre':centre.tolist(),
                                             'normal':normal.tolist(),'outer_radius':outer_radius})
        self.inboard_outlet(surface_at,vent_z,demister_z)
        self.fascia_seam([m.P[row[seam]] for row in rows],m.P[rows[0][seam+1]],leather)
        # Thin defroster inserts sit on the curved dash, close to the windscreen.
        for x in np.linspace(-.97,.97,25):
            surface,normal=surface_at(x,demister_z)
            rotation=np.stack((np.array((1.,0.,0.)),normal,c3.nrm(np.cross((1.,0.,0.),normal))))
            self.rounded(m,surface+normal*.0015,(.017,.001,.04),(15,16,18),rotation=rotation,exponent=.2)
        self.info['dash_recess_m']=self.dash_recess

    def measured_frame(self):
        from dash3d import ASPECT_Y
        layout = instrument_layout(self.ck.art)
        # Keep the entire indicator row inside the sightline between the
        # steering rim and the top of the column. Use one uniform scale
        # for the picture's apertures, lenses, screws and warning strip.
        items = layout['dials'] + layout['lamps']
        top = min(item['c'][1]*ASPECT_Y - item['r'] for item in items)
        bottom = max(item['c'][1]*ASPECT_Y + item['r'] for item in items)
        axis = np.mean([item['c'][0] for item in layout['lamps']])
        extent = max(abs(item['c'][0]-axis)+item['r'] for item in items)
        scale = min(.166/(bottom-top), .162/extent)*self.cluster_scale
        def local(x,y):
            return ((x-axis)*scale, ((top+bottom)*.5-y*ASPECT_Y)*scale-.005*self.cluster_scale)
        return layout,local,scale

    def column_housing(self):
        """Fixed, tapered lower pod with a recessed bearing around the rotating shaft."""
        m = self.mesh
        axis, up = self.axis, self.upright
        side = np.cross(up, axis)
        hub = self.nominal_eye(self.ck.spec) + self.wheel_offset - axis*.04
        start = self.shaft_depth
        end = ((hub - self.cluster_centre) @ self.normal + .035) / (axis @ self.normal)
        if end - start < .045:
            raise ValueError('Insufficient clearance between hub and binnacle')
        # A rounded nose and a shadow seam lead into the wider flange.
        # Return the underside through the bore to make a closed shell.
        profile = [(start, .030, .030), (start, .038, .038),
                   (start+.004, .044, .042), (start+.012, .050, .043),
                   (start+.014, .048, .042), (start+.017, .051, .043),
                   (end-.030, .076, .046), (end-.018, .085, .047),
                   (end-.008, .089, .048), (end, .089, .048),
                   (end, .025, .025), (start+.004, .025, .025)]
        rings = []
        for i, (z, w, h) in enumerate(profile):
            a, b = profile[i-1], profile[(i+1) % len(profile)]
            row = []
            for t in np.arange(21)*(2*math.pi/21):
                u, v = side*math.cos(t), up*math.sin(t)
                p = hub-axis*z + u*w + v*h
                tangent = up*h*math.cos(t) - side*w*math.sin(t)
                along = -axis*(b[0]-a[0]) + u*(b[1]-a[1]) + v*(b[2]-a[2])
                normal = np.cross(along,tangent)
                shade = .54 if i in (0,4,10,11) else 1.16
                row.append(m.vert(p,normal,DARK*shade,bake=2,gloss=.09))
            rings.append(row)
        for k, row in enumerate(rings):
            other = rings[k-1]
            for i in range(len(row)):
                m.quad(other[i-1],row[i-1],row[i],other[i],m.N[row[i]]+m.N[other[i]])
        self.info['column_housing'] = dict(nose=(hub-axis*start).tolist(), base=(hub-axis*end).tolist(),
                                           exposed=self.column_gap, panel_scale=self.cluster_scale)

    def cluster(self, dial_hd=None):
        from dash3d import ASPECT_Y, earcut
        c3,m,C=self.c3,self.mesh,self.cluster_centre
        layout,local,scale = self.instrument_frame
        outline = np.array([local(x,y) for x,y in layout['outline']])
        outline[:,0] *= 1.10
        outline[:,1] += .017*self.cluster_scale
        outline[[0,-1],1] = -.132*self.cluster_scale
        if np.max(abs(outline[:,0])) > self.pod_half_width:
            raise ValueError('Measured instrument hood exceeds its mounting bay')

        # Closed outer cowl, open front: instrument wells are cut out of the panel.
        outlines=[]
        for depth,ratio in ((-.19,.90),(-.045,1.),(.012,1.)):
            row = [self.face_point(C,x*ratio,y*ratio,depth*self.cluster_scale) for x,y in outline]
            if not outlines:
                # The rear flange remains on the original mounting surface.
                eye = self.nominal_eye(self.ck.spec)
                row = [eye + (p-eye)/self.cluster_scale for p in row]
            outlines.append(row)
        for front,back in zip(outlines[:-1],outlines[1:]):
            for i in range(len(outline)):
                j=(i+1)%len(outline)
                points=[front[i],front[j],back[j],back[i]]
                normal=c3.nrm(np.cross(np.asarray(points[1])-points[0],np.asarray(points[2])-points[0]))
                middle=np.mean(points,axis=0)-C
                if normal @ middle < 0: normal=-normal
                self.quad(m,points,normal,DARK)
        # Rolled edge, inset return and a fine contrast welt. Join the
        # ends along the straight bottom edge to keep the piping smooth.
        front=outlines[-1]
        inner=[self.face_point(C,x*.96,y*.94,.001) for x,y in outline]
        for j in range(len(front)):
            self.quad(m,[front[j-1],front[j],inner[j],inner[j-1]],self.normal,DARK*.53,bake=2)
        for path,radius,colour in ((front,.009,DARK*1.14),(inner,.0035,METAL*.65)):
            c3.tube(m,path+[path[0]],[radius]*(len(path)+1),colour,sides=8,up=self.normal,caps=False)
        dials = [(d,*local(*d['c']),d['r']*scale) for d in layout['dials']]
        holes=[np.array([(x+math.cos(a)*(r+.001),y+math.sin(a)*(r+.001))
                         for a in np.linspace(0,2*math.pi,48,endpoint=False)])
               for _,x,y,r in dials]
        points,faces=earcut(outline,holes)
        ids=[m.vert(self.face_point(C,x,y,-.002),self.normal,DARK*.50,bake=2) for x,y in points]
        for a,b,c in faces: m.tri(ids[a],ids[b],ids[c],self.normal)
        # Close the rear volume; this cannot cover the recessed faces at the front.
        ids=[m.vert(p,-self.normal,DARK) for p in outlines[0]]
        for j in range(1,len(ids)-1):m.tri(ids[0],ids[j+1],ids[j],-self.normal)
        for feature,x,y,radius in dials:
            centre=self.face_point(C,x,y)
            self.dial(feature,centre,radius,dial_hd)

        screw = .065 * min(radius for d,_,_,radius in dials if d['name'] in ('speed','rpm'))
        for x,y in layout['bolts']:
            p=self.face_point(C,*local(x,y),-.002)
            c3.disc(m,p+self.normal*.001,self.normal,screw*1.25,BLACK,sides=12)
            c3.disc(m,p+self.normal*.002,self.normal,screw,METAL*.68,sides=12)
            slot = self.c3.nrm(self.right+self.up)*screw*.9
            cross = self.c3.nrm(self.right-self.up)*screw*.2
            q=p+self.normal*.0026
            self.quad(m,[q-slot-cross,q+slot-cross,q+slot+cross,q-slot+cross],self.normal,BLACK)
        for lens in layout['lamps']:
            self.gear_lens(lens,self.face_point(C,*local(*lens['c'])),lens['r']*scale)
        a,b,c,d=layout['strip']
        point=self.face_point(C,*local((a+c)*.5,(b+d)*.5))
        self.status_window(layout['strip'],point,(c-a)*scale,(d-b)*ASPECT_Y*scale)
        self.info['lamp_parts']=len(self.lamps)
        self.info['instrument_fasteners']=len(layout['bolts'])
        self.info['warning_strip']=point.tolist()
        self.info['instrument_centres']={name:info['centre'].tolist() for name,info in self.dials.items()}
        self.column_housing()

    def console_surface(self, x, z):
        profile=np.array([(-.57,.79),(-.36,.63),(-.12,.50),(.35,.47)])
        i=int(np.clip(np.searchsorted(profile[:,0],z)-1,0,len(profile)-2))
        z0,y0=profile[i];z1,y1=profile[i+1]
        mapped_z=profile[:,0]-self.dash_recess*np.array((1.,.55,0.,0.))
        fraction=(z-z0)/(z1-z0)
        slope=(y1-y0)/(mapped_z[i+1]-mapped_z[i])
        physical_z=mapped_z[i]+fraction*(mapped_z[i+1]-mapped_z[i])
        point=np.array((x,y0+fraction*(y1-y0),self.layout[2]+physical_z))
        normal=self.c3.nrm((0.,1.,-slope))
        up=self.c3.nrm((0.,normal[2],-normal[1]))
        return point,normal,up

    def centre_stack(self):
        c3,m,E=self.c3,self.mesh,self.layout
        # Sloped centre stack joins the tunnel; no floating rectangular fascia.
        rows=[(-.57,.79,.18),(-.36,.63,.18),(-.12,.50,.17),(.35,.47,.16)]
        rows=[(E[2]+z-self.dash_recess*blend,y,w)
              for (z,y,w),blend in zip(rows,(1.,.55,0.,0.))]
        for (z0,y0,w0),(z1,y1,w1) in zip(rows[:-1],rows[1:]):
            top=[np.array((-w0,y0,z0)),np.array((w0,y0,z0)),np.array((w1,y1,z1)),np.array((-w1,y1,z1))]
            normal=c3.nrm(np.cross(top[1]-top[0],top[2]-top[0]))
            if normal[1]<0:normal=-normal
            self.quad(m,top,normal,(38,39,41))
            for side in (-1,1):
                p=[np.array((side*w0,y0,z0)),np.array((side*w1,y1,z1)),
                   np.array((side*w1,self.ck.floor_y+.03,z1)),np.array((side*w0,self.ck.floor_y+.03,z0))]
                self.quad(m,p,(side,0,0),LEATHER*.83)
        # Rolled piping follows the top edges of the transmission tunnel.
        for side in (-1, 1):
            seam = [np.array((side*w,y,z)) for z,y,w in rows]
            c3.tube(m, seam, [.009]*len(rows), LEATHER*1.1, sides=10)
        # Mount each control on the actual sloping console frame, not the vertical
        # instrument plane; that keeps the buttons and backlit legends out of the shell.
        surface,normal,up=self.console_surface(0.,-.465)
        radio=surface+normal*.016
        self.panel(m,radio,(.135,.040,.016),(15,17,19),normal,up)
        display=radio+normal*.017+up*.010
        self.panel(m,display,(.082,.010,.003),(45,64,50),normal,up)
        self.lit_label('radio',display+normal*.004,.125,.017,'AUDIO',(165,220,155),normal,up)
        for x in (-.11,.11):
            centre=radio+self.right*x
            c3.tube(m,[centre+normal*.016,centre+normal*.024],[.012,.012],(69,72,73),sides=20,up=up)
        legends=(('FAN','A/C','DEF','REC','HAZ'),('LAMP','REAR','FOG','LOCK','DIM'))
        for row in range(2):
            for column in range(5):
                surface,normal,up=self.console_surface((2-column)*.050,-.32+row*.05)
                self.panel(m,surface+normal*.006,(.018,.012,.006),(29,31,34),normal,up)
                label=legends[row][column]
                self.lit_label('switch_'+label,surface+normal*.013,.033,.011,label,normal=normal,up=up)
        for x,label in ((.09,'FAN'),(-.09,'TEMP')):
            surface,normal,up=self.console_surface(x,-.16)
            c3.tube(m,[surface+normal*.003,surface+normal*.023],[.025,.025],(49,51,53),sides=28,up=up)
            c3.disc(m,surface+normal*.032,normal,.022,(68,69,67),sides=28,up_hint=up)
            self.lit_label('climate_'+label,surface+up*.042+normal*.002,.060,.014,label,normal=normal,up=up)
        # An open, six-slot metal H gate around the manual lever.
        gate=np.array((0.,.505,E[2]-.055))
        # Separate metal ribs leave actual H-shaped openings down into a dark well.
        self.rounded(m,gate+(0.,-.006,0.),(.102,.002,.077),BLACK,exponent=.17)
        for x in (-.080,.080):
            self.rounded(m,gate+(x,0.,0.),(.020,.008,.075),METAL,exponent=.12)
        for z in (-.065,.065):
            self.rounded(m,gate+(0.,0.,z),(.060,.008,.010),METAL,exponent=.12)
        for x in (-.026,.026):
            for z in (-.032,.032):
                self.rounded(m,gate+(x,0.,z),(.018,.008,.023),METAL,exponent=.12)
        knob=gate+np.array((0.,.17,-.022))
        c3.tube(m,[gate,knob],[.008,.007],METAL,sides=16)
        self.rounded(m,knob,(.027,.034,.027),(23,24,25),exponent=.8)
        self.info['gear_lever']=knob.tolist()

    def build(self, dial_hd=None):
        self.instrument_frame = self.measured_frame()
        for name,build in (('dashboard',self.dashboard),('binnacle',lambda:self.cluster(dial_hd)),
                           ('console',self.centre_stack)):
            start=self.mesh.tris();build();self.sections[name]=(start,self.mesh.tris())
        self.info['sections']=self.sections
        self.info['tris']=self.mesh.tris()
        return self

    def window_frames(self, mesh):
        """Fit the roof seals to the windscreen header and the side windows."""
        ck, car, c3 = self.ck, self.ck.car, self.c3
        panes = car.T[car.glass]
        normals = car.Nf[car.glass]
        front = panes[(normals[:, 2] < -.15) & (abs(normals[:, 0]) < .45)
                      & (panes[:, :, 2].max(1) < self.E[2])].reshape(-1, 3)
        if not len(front):
            return {}
        upper = front[front[:, 1] > front[:, 1].max() - .001]
        anchors = {}
        for side in (-1, 1):
            glass = panes[(normals[:, 0] * side > .45)
                          & (panes[:, :, 2].min(1) < self.E[2])].reshape(-1, 3)
            if not len(glass):
                return {}
            top = upper[np.argmax(upper[:, 0] * side)]
            foot = glass[np.argmin(glass[:, 2])]
            rear = glass[np.argmax(glass[:, 1])]
            belt = glass[np.argmin(glass[:, 1])]
            if not (foot[2] < top[2] < rear[2] and top[1] > foot[1] > belt[1]
                    and top[0] * side > 0):
                return {}
            anchors[side] = (foot, top, rear, belt)

        # The edging sits inside the panes, with a folded return on the roof.
        header = []
        for side, (_, top, rear, _) in anchors.items():
            inside = np.array((-side, 0., 0.))
            b = top + inside * .012 + (0., -.032, .015)
            c = rear + inside * .015 + (0., -.036, -.01)
            header.append(b)
            c3.tube(mesh, [b, c], [.026, .024], ck.head * .72, sides=12)
            c3.tube(mesh, [b + (0., -.024, 0.), c + (0., -.021, 0.)],
                    [.006, .006], BLACK * 1.65, sides=8)
            c3.tube(mesh, [b + inside * .026, c + inside * .022],
                    [.004, .004], ck.head * 1.3, sides=6)
        c3.tube(mesh, header, [.019, .019], ck.head * .72, sides=12, flat=1.5)
        lip = [p + (0., -.015, -.012) for p in header]
        c3.tube(mesh, lip, [.005, .005], BLACK * 1.5, sides=8)
        return anchors

    def shell(self):
        """Line the actual cabin, not the reconstructed car's thousands of wheel-well faces."""
        c3,ck,car,E=self.c3,self.ck,self.ck.car,self.E
        mesh=c3.Mesh()
        from mirror_optics import select_rear_aperture
        # The rear window separates cabin trim from the engine cover.
        rear = select_rear_aperture(car.T, car.glass)['vertices'][:,2].max()
        centres=car.T.mean(1)
        opaque=~car.glass
        patterns=getattr(car,'pattern',np.zeros(len(car.T),dtype=np.uint32))
        cabin_surface=((patterns>>29)!=6)&((patterns&255)!=c3.PATTERN_MIRROR)
        candidates=(opaque & cabin_surface & (car.area>1e-6)
                    & (np.einsum('ij,ij->i',car.Nf,E-centres)<-1e-4)
                    & (centres[:,1]>=ck.floor_y+.15)
                    & (car.T[:,:,1].min(1)>=ck.floor_y-.02)
                    & (car.T[:,:,2].max(1)<=rear+.001)
                    & ~((centres[:,2]<E[2]-.9)&(centres[:,1]<E[1]-.12)))
        occluders=car.T[opaque]
        lower,upper=occluders.min(1),occluders.max(1)
        visible=[]
        for face in np.flatnonzero(candidates):
            target=centres[face]
            direction=target-E
            distance=np.linalg.norm(direction)
            if distance<1e-6:continue
            # Exact segment AABB broad phase; off-cabin faces cannot obscure this segment.
            near=np.all(upper>=np.minimum(E,target)-.011,axis=1)&np.all(lower<=np.maximum(E,target)+.011,axis=1)
            if near.any():
                hit,_=c3.ray_tris(E[None],(direction/distance)[None],occluders[near])
                if hit[0]<distance-.01:continue
            visible.append(int(face))
        sums={}
        key=lambda p:tuple(np.rint(p*100000).astype(np.int64))
        for face in visible:
            for point in car.T[face]:
                token=key(point)
                sums[token]=sums.get(token,np.zeros(3))+car.Nf[face]*car.area[face]
        # Check each shared corner once, including glazing over the door returns.
        shell_lo, shell_hi = car.T.min(1), car.T.max(1)
        def lining(point):
            p = point - c3.nrm(sums[key(point)])*.016
            over = ((shell_lo[:,0] <= p[0]) & (shell_hi[:,0] >= p[0]) &
                    (shell_lo[:,2] <= p[2]) & (shell_hi[:,2] >= p[2]) & (shell_hi[:,1] > p[1]))
            if not over.any() or not np.isfinite(c3.ray_tris(p, (0.,1.,0.), car.T[over])[0][0]):
                p += c3.nrm(np.array((0., ck.floor_y, p[2])) - p)*.009
            return p

        corners = {}
        for face in visible:
            centre=centres[face]
            colour=ck.head if car.Nf[face,1]>.6 and centre[1]>self.layout[1]+.05 else (DARK if centre[1]>self.layout[1]-.05 else LEATHER*.82)
            ids=[]
            for point in car.T[face]:
                token = key(point)
                if token not in corners:
                    corners[token] = lining(point)
                ids.append(mesh.vert(corners[token],-car.Nf[face],colour))
            # Pad only the actual pillar triangles. Keep their edges fixed.
            # A straight cover across the glass corners cuts the sightline to the far mirror.
            verts = np.array([mesh.P[i] for i in ids])
            if (centre[2] < E[2] and abs(centre[0]) > abs(self.layout[0])
                    and centre[1] > E[1]-.15 and np.ptp(verts[:,2]) > .12):
                normal = -car.Nf[face]
                crown = verts.mean(0)
                reach = .012
                inner = []
                for p in verts:
                    q = .80*p + .20*crown
                    inner.append(mesh.vert(q + c3.nrm(E-q)*reach, normal, DARK*1.17, bake=2, gloss=.08))
                for i in range(3):
                    mesh.quad(ids[i-1],ids[i],inner[i],inner[i-1],normal)
                mesh.tri(*inner,normal)
            else:
                mesh.tri(ids[0],ids[2],ids[1],-car.Nf[face])
        rows=[]
        for z in np.linspace(E[2]-1.35,E[2]+.45,7):
            origin=np.array([[0.,ck.floor_y+.01,z]])
            left,_=c3.ray_tris(origin,np.array([[1.,0.,0.]]),car.T)
            right,_=c3.ray_tris(origin,np.array([[-1.,0.,0.]]),car.T)
            xl=min(float(left[0]),1.30)-.07
            xr=min(float(right[0]),1.30)-.07
            rows.append((mesh.vert((xl,ck.floor_y,z),(0,1,0),(35,31,27)),
                         mesh.vert((-xr,ck.floor_y,z),(0,1,0),(35,31,27))))
        for (a,b),(c,d) in zip(rows[:-1],rows[1:]):mesh.quad(a,b,d,c,(0,1,0))
        ck.info['shell_tris']=mesh.tris()
        ck.info['shell_source_faces']=len(visible)
        ck.info['shell_method']='actual cabin lining with segment visibility; no all-body pairwise intersections'
        return mesh

    def upholstered_seat(self, mesh, x, hide):
        """Shape a ribbed insert between the bolsters in the seat's reclined frame."""
        ck, c3 = self.ck, self.c3
        ck.seat(mesh, x, hide * .90, hide * .76)
        tilt = math.radians(22)
        up = np.array((0., math.cos(tilt), math.sin(tilt)))
        fore = np.array((0., math.sin(tilt), -math.cos(tilt)))
        base = np.array((x, self.E[1] - .74, self.E[2] + .045))
        # Cushion channels with rounded shoulders and a darker tuck on either side.
        rows = []
        for h, width, pad in ((.035, .122, .036), (.07, .139, .051), (.23, .143, .058),
                              (.43, .14, .053), (.54, .126, .05), (.57, .111, .037)):
            row = []
            for t in np.linspace(-1., 1., 25):
                u = math.pi * 6 * (t + 1.)
                roll = .5 - .5 * math.cos(u)
                pos = base + (width * t, 0., 0.) + up * h + fore * (pad + .007 * roll)
                normal = c3.nrm(fore - (.46 * math.sin(u), 0., 0.))
                row.append(mesh.vert(pos, normal, hide * (.68 + .37 * roll), bake=2, gloss=.08))
            rows.append(row)
        for a, b in zip(rows, rows[1:]):
            for i in range(len(a) - 1):
                mesh.quad(a[i], a[i+1], b[i+1], b[i], fore)
        # Turn the exposed edges back into the underlying cushion.
        for border, normal in ((rows[0], -up), (rows[-1], up),
                               ([row[0] for row in rows], (-1.,0.,0.)),
                               ([row[-1] for row in rows], (1.,0.,0.))):
            for i, j in zip(border, border[1:]):
                a, b = mesh.P[i], mesh.P[j]
                self.quad(mesh, [a,b,b-fore*.04,a-fore*.04], normal, hide*.62)
        for edge in (0, -1):
            line = [mesh.P[row[edge]] for row in rows]
            c3.tube(mesh, line, [.005] * len(line), hide * 1.19, sides=7, up=fore)
        inset = base + up * .74 + fore * .037
        c3.superellipsoid(mesh, inset, (.10, .075, .016), hide, np.array([(1., 0., 0.), up, -fore]),
                          .45, .45, 16, 8)

    def door_trim(self, mesh, side, anchors, hide):
        """Sewn door insert, window seal and pull attached to the padded inner card."""
        c3, ck = self.c3, self.ck
        foot, _, rear, belt = anchors
        inside = np.array((-side, 0., 0.))
        top = belt[1] - .016
        # Stop the forward end at the fascia return, behind the vent ring.
        front = max(foot[2], belt[2], self.dash_origin[2] - .945)
        # On a narrow door, trim the end to stay outside the ray tangent to
        # the driver's vent. A bounding sphere includes the raised bezel.
        x = belt[0] - side * .082
        if side * self.E[0] > 0 and self.info.get('dash_mounts'):
            vent = max(self.info['dash_mounts'], key=lambda item: side * item['centre'][0])
            delta = np.asarray(vent['centre']) - self.E
            across, depth, radius = side * delta[0], -delta[2], vent['outer_radius']
            span = math.sqrt(across**2 + depth**2 - radius**2)
            tangent = (across * depth + radius * span) / (depth**2 - radius**2)
            # The leading cap reaches 80 mm inboard. The insert begins behind it.
            front = max(front, self.E[2] - (side * (x - self.E[0]) - .080) / tangent)
        end = rear[2] - .045
        length = end - front
        height = top - ck.floor_y
        if length < .85 or height < .36:
            return
        centre = np.array((x, top - .5 * height, .5 * (front + end)))
        self.rounded(mesh, centre, (.069, .5 * height, .5 * length), hide * .75)
        # Diagonal padded ribs run into the piping at both edges.
        def point(u, v, depth):
            return np.array((x - side * depth, top - v * height, front + length * u))

        rows = []
        for v in (.04, .075, .31, .36):
            row = []
            for t in np.linspace(0., 1., 65):
                u = .08 + .84*t + (v-.2)*t*(1.-t)
                angle = t * 32 * math.pi
                crest = .5 - .5 * math.cos(angle)
                relief = .009 * crest if .04 < v < .36 else -.006
                normal = inside + (0., .09 * math.sin(angle), -.31 * math.sin(angle))
                row.append(mesh.vert(point(u,v,.079 + relief), normal, hide * (.76 + .31*crest),
                                     bake=2, gloss=.10))
            rows.append(row)
        for a, b in zip(rows, rows[1:]):
            for i in range(len(a) - 1):
                mesh.quad(a[i], a[i+1], b[i+1], b[i], inside)
        for v in (.04, .36):
            for depth, radius, colour in ((.073,.008,hide*.54), (.08,.003,hide*1.3)):
                c3.tube(mesh, [point(.056,v,depth), point(.944,v,depth)], [radius]*2, colour)
        # A soft rolled cap runs from the window seal to the inside welt.
        lip = [(-.075,.029),(-.071,-.014),(-.036,-.02),(.028,-.02),(.065,0.),(.08,.034)]
        rows = []
        for u in (.02, .98):
            row = []
            for i, (depth, drop) in enumerate(lip):
                d, y = np.subtract(lip[min(len(lip)-1,i+1)], lip[max(0,i-1)])
                normal = (d * np.array((0.,1.,0.)) + y * inside)
                row.append(mesh.vert(point(u,drop,depth), normal, hide*.86, bake=2, gloss=.11))
            rows.append(row)
        a,b = rows
        for i in range(len(a)-1):
            mesh.quad(a[i],a[i+1],b[i+1],b[i],mesh.N[a[i]])
        c3.tube(mesh, [point(.02,-.012,-.056), point(.98,-.012,-.056)], [.012]*2, BLACK)
        pull = [point(u,v,d) for u,v,d in ((.35,.49,.055),(.385,.415,.136),(.586,.415,.136),(.621,.49,.055))]
        c3.tube(mesh, pull, [.023,.018,.018,.023], hide * 1.15, sides=12)
        for p in (pull[0],pull[-1]):
            c3.superellipsoid(mesh, p, (.029,.042,.049), DARK*.68, nu=12)
        centre = point(.20,.68,.069)
        c3.disc(mesh,centre,inside,.087,BLACK,sides=32)
        c3.torus(mesh, centre, inside, .087, .006, DARK, nu=32)
        for y in np.linspace(-.075,.075,11):
            span = math.sqrt(.087**2-y*y)
            ends = [centre + inside*.002 + (0.,y,z) for z in (-span,span)]
            c3.tube(mesh, ends, [.0025]*2, DARK*.7, sides=5)

    def interior(self):
        mesh = self.c3.Mesh()
        leather = getattr(self.ck, 'leather', None)
        hide = LEATHER if leather is None else np.asarray(leather, dtype=float)
        anchors = self.window_frames(mesh)
        for side in (-1, 1):
            x = side * self.layout[0]
            self.upholstered_seat(mesh, x, hide)
            # Carpet and a ribbed heel pad lie between the seat base and firewall.
            pad = np.array((x, self.ck.floor_y + .007, self.E[2] - .83))
            self.c3.superellipsoid(mesh, pad, (.24,.007,.32), hide*.49, e1=.18, e2=.18, nu=16)
            if x * self.E[0] > 0:
                for dz in np.linspace(-.11, .11, 12):
                    self.c3.box(mesh, pad + (0.,.008,dz), (.16,.003,.008), DARK*.68)
            if anchors:
                self.door_trim(mesh, side, anchors[side], hide)
        self.info['window_frames'] = len(anchors)
        self.mirror(mesh)
        return mesh

    def mirror(self, mesh):
        from shadow_mirrors import build_interior_mirror
        assembly,report=build_interior_mirror(self.c3,self.ck.car,self.E)
        mesh.add(assembly)
        self.info['mirror']=report
        self.ck.info['mirror']=report['centre']
