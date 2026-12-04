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


def dial_texture(maximum, label, divisions=10, red_from=None, name=None):
    """Original, legible instrument artwork; only the dial face is a texture. NAME, the car's name read from the user's
    files (cockpit3d.model_title), is printed under the label; without one the dial carries no name."""
    image = Image.new('RGBA', (256, 256), (13, 15, 17, 0))
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=17)
    small = ImageFont.load_default(size=13)
    for i in range(divisions * 5 + 1):
        value = maximum * i / (divisions * 5)
        angle = math.radians(-132 + 264 * i / (divisions * 5))
        major = i % 5 == 0
        colour = (221, 78, 55, 255) if red_from is not None and value >= red_from else (220, 223, 213, 255)
        r0, r1 = (94 if major else 101), 110
        def point(r):
            return 128 + math.sin(angle) * r, 128 - math.cos(angle) * r
        draw.line((*point(r0), *point(r1)), fill=colour, width=3 if major else 2)
        if major:
            text = str(round(value))
            draw.text(point(77), text, font=font, anchor='mm', fill=(220, 223, 213, 255))
    draw.text((128, 172), label, font=small, anchor='mm', fill=(190, 195, 186, 255))
    if name:
        draw.text((128, 189), name, font=small, anchor='mm', fill=(123, 128, 124, 255))
    return np.asarray(image).copy()


class ShadowInterior:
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
        self.spec = dict(tint=(1., .84, .58), needle=(237, 96, 42), glow=.48, light=1.5, light_range=.9)
        self.info = {'design': 'shadow_1995_3d', 'reference': 'separate upright instrument pod and gated console'}
        self.normal = self.c3.nrm((0., .12, 1.))
        self.right = np.array((-1., 0., 0.))
        self.up = self.c3.nrm(np.cross(self.normal, self.right))
        if self.up[1] < 0:
            self.up = -self.up
        self.wheel_centre = self.E + (0., -.285, -.41)
        self.wheel_radius = .185
        self.wheel_tilt = math.radians(22)
        self.cluster_centre = self.dash_origin + (0., -.27, -.87)
        self.sections = {}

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

    def textured_disc(self, mesh, centre, radius, texture, *, glow=False):
        n, right, up = self.normal, self.right, self.up
        base, size = self.ck.atlas.add(texture)
        pattern = (6 | 0x4000 | (2 << 8)) if glow else 5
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

    def dial(self, name, centre, radius, maximum, label, divisions, red_from=None, static_angle=None):
        c3, mesh, n = self.c3, self.mesh, self.normal
        self.circular_ring(mesh, centre, radius, .022, BLACK)
        c3.torus(mesh, centre+n*.002, n, radius+.003, .005, (93, 98, 102), nu=48, nv=8, up_hint=self.up)
        face = centre - n*.021
        art = dial_texture(maximum, label, divisions, red_from, getattr(self.ck.car, 'title', None))
        self.textured_disc(mesh, face, radius-.001, art)
        self.textured_disc(self.glow, face, radius-.001, art, glow=True)
        c3.disc(self.cover, centre+n*.006, n, radius+.001, (255,255,255), sides=48, up_hint=self.up)
        self.dials[name] = dict(centre=face, normal=n, up=self.up, right=self.right, radius=radius)
        if static_angle is not None:
            angle = math.radians(static_angle)
            direction = self.up*math.cos(angle)+self.right*math.sin(angle)
            side = self.c3.nrm(np.cross(n,direction))
            tip, tail = face+n*.006+direction*radius*.82, face+n*.006-direction*radius*.12
            pointer=[tail+side*.002,tip+side*.001,tip-side*.001,tail-side*.002]
            self.quad(mesh,pointer,n,(236,98,45),bake=False)
            self.quad(self.glow,pointer,n,(255,115,52),pat=2<<8,bake=False)
            c3.disc(mesh, face+n*.008, n, radius*.10, (20,22,24), sides=16, up_hint=self.up)

    def vent(self, centre, radius=.060, normal=None):
        c3, mesh = self.c3, self.mesh
        n=self.normal if normal is None else c3.nrm(normal)
        up=c3.nrm(np.cross(self.right,n))
        right=c3.nrm(np.cross(n,up))
        c3.tube(mesh,[centre-n*.013,centre-n*.001],[radius+.006]*2,DARK,sides=32,up=up,caps=False)
        c3.disc(mesh, centre-n*.007, n, radius, BLACK, sides=32, up_hint=up)
        c3.torus(mesh, centre, n, radius, .006, (66,67,68), nu=40,nv=8,up_hint=up)
        for y in np.linspace(-radius*.65,radius*.65,5):
            span=math.sqrt(max(radius*radius-y*y,0))*.85
            a=centre-right*span+up*y+n*.004
            b=centre+right*span+up*y+n*.004
            c3.tube(mesh,[a,b],[.003,.003],(39,40,42),sides=6,up=n)
        c3.tube(mesh,[centre-up*.016+n*.01,centre+up*.016+n*.01],[.005,.005],(94,94,91),sides=6,up=n)

    def dashboard(self):
        c3, m, E = self.c3, self.mesh, self.dash_origin
        # A low transverse padded dash under the windscreen, with a separate pod.
        from dash3d import resample
        profile = resample(np.array([(.91,-1.55),(.91,-1.48),(.88,-1.12),(.68,-.88),
                                     (.64,-.70),(.58,-.67),(.47,-.73),(.47,-1.48)]),48,closed=True)
        profile[:,1] += E[2]
        middle = profile.mean(axis=0)
        rows = []
        for x in (-1.12,1.12):
            row=[]
            for i,(y,z) in enumerate(profile):
                tangent=profile[(i+1)%len(profile)]-profile[(i-1)%len(profile)]
                normal=np.array((0.,tangent[1],-tangent[0]))
                if normal @ np.array((0.,y-middle[0],z-middle[1])) < 0:normal=-normal
                row.append(m.vert((x,y,z),normal,DARK))
            rows.append(row)
        for i in range(len(profile)):
            j=(i+1)%len(profile)
            m.quad(rows[0][i],rows[1][i],rows[1][j],rows[0][j],m.N[rows[0][i]])
        for side,row in zip((-1,1),rows):
            centre=m.vert((side*1.12,*middle),(side,0,0),DARK)
            for i in range(len(row)):m.tri(centre,row[i],row[(i+1)%len(row)],(side,0,0))
        self.rounded(m,(0.,E[1]-.55,E[2]-.69),(1.10,.08,.08),LEATHER,exponent=.20)
        # A slim lid on the lower passenger fascia, not a projecting glovebox block.
        front=E[2]-.607
        self.panel(m,(-.58,E[1]-.55,front),(.40,.055,.006),LEATHER*.9,
                   normal=np.array((0.,0.,1.)),up=np.array((0.,1.,0.)))
        c3.tube(m,[np.array((-.98,E[1]-.495,front+.007)),np.array((-.18,E[1]-.495,front+.007))],
                [.0015,.0015],LEATHER*.48,sides=6)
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
        for x in (1.01,-1.01,-.20):
            surface,normal=surface_at(x,E[2]-.99)
            centre=surface+normal*.014
            self.vent(centre,normal=normal)
            self.info['dash_mounts'].append({'surface':surface.tolist(),'centre':centre.tolist(),'normal':normal.tolist()})
        # Thin defroster inserts sit on the curved dash, close to the windscreen.
        for x in np.linspace(-.97,.97,25):
            surface,normal=surface_at(x,E[2]-1.40)
            rotation=np.stack((np.array((1.,0.,0.)),normal,c3.nrm(np.cross((1.,0.,0.),normal))))
            self.rounded(m,surface+normal*.0015,(.017,.001,.04),(15,16,18),rotation=rotation,exponent=.2)
        self.info['dash_recess_m']=self.dash_recess

    def cluster(self):
        c3,m,C=self.c3,self.mesh,self.cluster_centre
        outline=np.array([(-.405,-.145),(-.415,-.04),(-.385,.10),(-.30,.16),(-.14,.185),
                          (.14,.185),(.30,.16),(.385,.10),(.415,-.04),(.405,-.145)])
        # Closed outer cowl, open front: instrument wells are cut out of the panel.
        outlines=[]
        for depth,scale in ((-.19,.90),(-.045,1.),(.012,1.)):
            outlines.append([self.face_point(C,x*scale,y*scale,depth) for x,y in outline])
        for front,back in zip(outlines[:-1],outlines[1:]):
            for i in range(len(outline)):
                j=(i+1)%len(outline)
                points=[front[i],front[j],back[j],back[i]]
                normal=c3.nrm(np.cross(np.asarray(points[1])-points[0],np.asarray(points[2])-points[0]))
                middle=np.mean(points,axis=0)-C
                if normal @ middle < 0: normal=-normal
                self.quad(m,points,normal,DARK)
        # Outline rolls continuously around the instrument panel.
        c3.tube(m,outlines[-1]+[outlines[-1][0]],[.009]*(len(outline)+1),DARK*.62,sides=10,up=self.normal,caps=False)
        dial_layout=[('speed',-.108,.02,.080,350,'km/h',7,None,None),
                     ('rpm',.108,.02,.080,10,'x1000',10,8,None),
                     ('fuel',-.305,.035,.043,100,'FUEL',4,None,-34),
                     ('oil',-.295,-.078,.040,8,'OIL',4,None,8),
                     ('water',.305,.035,.043,120,'TEMP',4,110,-12),
                     ('volts',.295,-.078,.040,16,'VOLT',4,None,40)]
        holes=[np.array([(x+math.cos(a)*(r+.001),y+math.sin(a)*(r+.001))
                         for a in np.linspace(0,2*math.pi,48,endpoint=False)])
               for _,x,y,r,*_ in dial_layout]
        from dash3d import earcut
        points,faces=earcut(outline,holes)
        ids=[m.vert(self.face_point(C,x,y,-.002),self.normal,(21,23,25)) for x,y in points]
        for a,b,c in faces: m.tri(ids[a],ids[b],ids[c],self.normal)
        # Close the rear volume; this cannot cover the recessed faces at the front.
        ids=[m.vert(p,-self.normal,DARK) for p in outlines[0]]
        for j in range(1,len(ids)-1):m.tri(ids[0],ids[j+1],ids[j],-self.normal)
        for name,x,y,r,maximum,label,count,red,angle in dial_layout:
            self.dial(name,self.face_point(C,x,y),r,maximum,label,count,red,angle)
        for x,colour in ((-.16,(55,115,55)),(-.08,(160,110,30)),(0.,(160,40,25)),(.08,(160,110,30)),(.16,(55,115,55))):
            p=self.face_point(C,x,-.105,.001)
            self.panel(m,p,(.014,.006,.003),colour)
        self.info['instrument_centres']={name:info['centre'].tolist() for name,info in self.dials.items()}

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
        for name,build in (('dashboard',self.dashboard),('binnacle',self.cluster),('console',self.centre_stack)):
            start=self.mesh.tris();build();self.sections[name]=(start,self.mesh.tris())
        self.info['sections']=self.sections
        self.info['tris']=self.mesh.tris()
        return self

    def shell(self):
        """Line the actual cabin, not the reconstructed car's thousands of wheel-well faces."""
        c3,ck,car,E=self.c3,self.ck,self.ck.car,self.E
        mesh=c3.Mesh()
        centres=car.T.mean(1)
        opaque=~car.glass
        patterns=getattr(car,'pattern',np.zeros(len(car.T),dtype=np.uint32))
        cabin_surface=((patterns>>29)!=6)&((patterns&255)!=c3.PATTERN_MIRROR)
        candidates=(opaque & cabin_surface & (car.area>1e-6)
                    & (np.einsum('ij,ij->i',car.Nf,E-centres)<-1e-4)
                    & (centres[:,1]>=ck.floor_y+.15)
                    & (car.T[:,:,1].min(1)>=ck.floor_y-.02)
                    & (centres[:,2]<=E[2]+1.)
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
        for face in visible:
            centre=centres[face]
            colour=ck.head if car.Nf[face,1]>.6 and centre[1]>self.layout[1]+.05 else (DARK if centre[1]>self.layout[1]-.05 else LEATHER*.82)
            ids=[]
            for point in car.T[face]:
                inset=c3.nrm(sums[key(point)])
                ids.append(mesh.vert(point-inset*.016,-car.Nf[face],colour))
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

    def interior(self):
        c3,ck,E=self.c3,self.ck,self.layout
        mesh=c3.Mesh()
        for x in (E[0],-E[0]):
            ck.seat(mesh,x,LEATHER*.92,LEATHER*.75)
        # Door armrests, pull handles and speaker grilles are real volumes.
        for side in (-1,1):
            x=side*1.07
            self.rounded(mesh,(x,.66,E[2]-.05),(.055,.105,.43),LEATHER,exponent=.20)
            self.rounded(mesh,(x-side*.06,.66,E[2]-.03),(.052,.031,.20),DARK,exponent=.25)
            c3.tube(mesh,[np.array((x-side*.09,.72,E[2]-.22)),np.array((x-side*.09,.72,E[2]-.04))],
                    [.010,.010],METAL,sides=12)
            centre=np.array((x-side*.065,.46,E[2]-.33))
            c3.disc(mesh,centre,(-side,0,0),.09,BLACK,sides=40,up_hint=(0,1,0))
            for y in np.linspace(-.06,.06,7):
                c3.tube(mesh,[centre+(-side*.002,y,-.062),centre+(-side*.002,y,.062)],
                        [.002,.002],(52,51,48),sides=6)
        self.mirror(mesh)
        return mesh

    def mirror(self, mesh):
        from shadow_mirrors import build_interior_mirror
        assembly,report=build_interior_mirror(self.c3,self.ck.car,self.E)
        mesh.add(assembly)
        self.info['mirror']=report
        self.ck.info['mirror']=report['centre']
