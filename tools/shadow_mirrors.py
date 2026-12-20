"""Physical mirror assemblies and the identity-guarded Screamer 1995 Shadow adapter."""
import numpy as np

MATTE = 7 << 29
EXTERIOR_MIRROR = 6 << 29  # Body paint, but not a surface to duplicate as cabin lining.


def closed_housing(c3, mesh, centre, half, colour, rotation, nu=32, nv=12):
    start=len(mesh.P);first_triangle=len(mesh.T)
    c3.superellipsoid(mesh,centre,half,colour,rotation,.25,.25,nu,nv)
    # cos(pi/2) is not exactly zero; fractional powers otherwise leave tiny pole rings.
    for row,sign in ((0,-1),(nv,1)):
        pole=np.asarray(centre)+np.array((0.,sign*half[1],0.))@rotation
        for i in range(nu):
            mesh.P[start+row*nu+i]=pole.copy()
            mesh.N[start+row*nu+i]=rotation[1]*sign
    mesh.T[first_triangle:]=[face for face in mesh.T[first_triangle:]
        if np.linalg.norm(np.cross(mesh.P[face[1]]-mesh.P[face[0]],mesh.P[face[2]]-mesh.P[face[0]]))>1e-12]


def mirror_assembly(c3, centre, normal, half_size, colour, *, body_material=False,
                    housing_margin=(.025,.023), depth=.039, setback=.040, bezel=.012):
    """Closed painted housing, dark bezel and an actual reflective plane."""
    centre=np.asarray(centre,float);normal=c3.nrm(normal)
    width,height=map(float,half_size)
    if not np.isfinite(centre).all() or min(width,height)<=0:
        raise ValueError('Invalid mirror dimensions or position')
    mesh=c3.Mesh();rotation=c3.frame_from(-normal,(0,1,0))
    right,up=rotation[:2]
    closed_housing(c3,mesh,centre-normal*setback,(width+housing_margin[0],height+housing_margin[1],depth),colour,rotation)
    outer=[centre+right*x*(width+bezel)+up*y*(height+bezel)+normal*.003
           for x,y in ((-1,-1),(1,-1),(1,1),(-1,1))]
    inner=[centre+right*x*width+up*y*height+normal*.003
           for x,y in ((-1,-1),(1,-1),(1,1),(-1,1))]
    outer_back=[p-normal*.017 for p in outer]
    inner_back=[p-normal*.009 for p in inner]
    def face(points,out):
        ids=[mesh.vert(p,out,(17,18,20),pat=MATTE if body_material else 0) for p in points]
        mesh.quad(*ids,out)
    for i,outward in enumerate((-up,right,up,-right)):
        j=(i+1)%4
        face((outer[i],outer[j],inner[j],inner[i]),normal)
        face((outer[i],outer_back[i],outer_back[j],outer[j]),outward)
        face((inner[i],inner[j],inner_back[j],inner_back[i]),-outward)
        face((outer_back[i],inner_back[i],inner_back[j],outer_back[j]),-normal)
    corners=[centre+right*x*width+up*y*height for x,y in ((-1,-1),(1,-1),(1,1),(-1,1))]
    pattern=c3.PATTERN_MIRROR | (MATTE if body_material else 0)
    ids=[mesh.vert(p,normal,(205,210,215),pat=pattern,bake=False) for p in corners]
    mesh.quad(*ids,normal)
    back=[p-normal*.006 for p in corners]
    face(tuple(reversed(back)),-normal)
    for i,outward in enumerate((-up,right,up,-right)):
        j=(i+1)%4
        face((corners[i],back[i],back[j],corners[j]),outward)
    return mesh,dict(centre=centre.tolist(),normal=normal.tolist(),half_size=[width,height],
                     right=right.tolist(),up=up.tolist(),corners=[p.tolist() for p in corners])


_GASKET_HALF = (.057, .035)
_GASKET_SEAT = .008
_GASKET_OUTLINE = (24, .73)


def supports_gasket(c3, points, centre, normal, half, outline, inset, reach):
    """Require backing beneath the whole rim, between the embedded base and the stalk."""
    a, b = _outline(*outline)
    right, up = c3.frame_from(-normal, (0., 1., 0.))[:2]
    ring = centre + half[0]*right*a + half[1]*up*b
    start = 2*max(inset, reach)
    origins = ring + start*normal
    ends = ring - inset*normal
    lo = np.minimum(origins, ends).min(0)
    hi = np.maximum(origins, ends).max(0)
    near = points[(points.min(1) <= hi).all(1) & (points.max(1) >= lo).all(1)]
    if not len(near):
        return False
    distance, _ = c3.ray_tris(origins, -normal, near)
    return bool(np.all((distance >= start - reach) & (distance <= start + inset)))


def body_mount(c3, triangles, side, mirror_z):
    """Find an opaque outward door/sail-panel anchor; never attach to glass."""
    triangles=np.asarray(triangles)
    positions=triangles['pos'].astype(float)
    opaque=(triangles['pattern'][:,0]&0x8000)==0
    points=positions[opaque]
    for z in (mirror_z-.12,mirror_z,mirror_z+.08):
        for y in (.96,.94,.92,.90,.88,.85,.82):
            origin=np.array((side*2.1,y,z));direction=np.array((-side,0.,0.))
            distance,face=c3.ray_tris(origin[None],direction[None],points)
            if not np.isfinite(distance[0]):continue
            point=origin+direction*distance[0]
            triangle=points[face[0]]
            normal=c3.nrm(np.cross(triangle[1]-triangle[0],triangle[2]-triangle[0]))
            if (1.10 < side*point[0] < 1.5 and side*normal[0] > .45
                    and supports_gasket(c3, points, point, normal, _GASKET_HALF, _GASKET_OUTLINE,
                                        _GASKET_SEAT, _GASKET_SEAT)):
                return point,normal
    raise ValueError('No verified opaque side-mirror attachment surface')


def exterior_paint(car):
    """Area-weighted exterior paint only; dark wheel liners are not the livery."""
    eligible=(~car.glass & ~car.decal & ((car.pattern>>29)!=7) & (car.area>1e-5)
              & (car.T[:,:,1].mean(1)>.55))
    selected=np.flatnonzero(eligible)
    if not len(selected):raise ValueError('No verified exterior paint samples')
    colours=np.array([car.texel_colour(int(i)) for i in selected])
    weights=car.area[selected]
    bins=(colours//32).astype(int)
    keys=bins[:,0]*64+bins[:,1]*8+bins[:,2]
    scores=np.bincount(keys,weights=weights,minlength=512)
    chosen=keys==scores.argmax()
    pigment=np.average(colours[chosen],axis=0,weights=weights[chosen])
    if np.ptp(pigment)<40:return pigment
    hue=pigment/max(np.linalg.norm(pigment),1e-8)
    direction=colours/np.maximum(np.linalg.norm(colours,axis=1),1e-8)[:,None]
    same_hue=(direction@hue)>.985
    values=colours[same_hue];area=weights[same_hue]
    brightness=values.max(1);order=np.argsort(brightness)
    cutoff=brightness[order[np.searchsorted(np.cumsum(area[order]),.80*area.sum())]]
    lit=brightness>=cutoff
    return np.average(values[lit],axis=0,weights=area[lit])


def _side_paint(c3, car, pigment):
    """Keep the same paint address as an opaque side panel for livery swaps."""
    panels = np.flatnonzero(~car.glass & ((car.pattern&255)==c3.PATTERN_ATLAS)
                            & ((car.pattern>>29)==0) & (np.abs(car.Nf[:,0])>.7)
                            & (car.area>1e-5) & (car.T[:,:,1].mean(1)>.55))
    if not len(panels):
        raise ValueError('No textured side panel for exterior mirror paint')
    colours = np.array([car.texel_colour(int(i)) for i in panels])
    # Prefer broad panels over small trim if both sample the same pigment.
    distance = np.linalg.norm(colours-pigment,axis=1)
    face = panels[np.lexsort((-car.area[panels],distance))[0]]
    vertices = car.v[car.tri_v[face]]
    base,size = int(vertices['tb'][0]),int(vertices['ts'][0])
    extent = np.array([(size&65535)+1,(size>>16)+1])
    texel = np.floor(vertices['uv'].astype(float).mean(0)*extent/256).clip(0,extent-1)
    return dict(uv=(texel+.5)*256/extent,tb=base,ts=size)


def _outline(count, exponent):
    """Superellipse in section, with the four axis intercepts exactly on axis."""
    angle = 2*np.pi*np.arange(count)/count
    def power(v):
        return (np.sign(v)*np.where(abs(v)<1e-8,0.,abs(v))**exponent)[:,None]
    return power(np.cos(angle)), power(np.sin(angle))


def _loft(c3, mesh, rings, materials, *, reverse=False, sample=None):
    """Close the ends and smooth across rings up to a change in material.

    Section zero is the first cap, followed by one section between each
    pair of rings and finally the last cap. Material ranges end exclusive.
    """
    count = len(rings[0])
    points = np.vstack([*rings,rings[0].mean(0),rings[-1].mean(0)])
    a = np.arange(count)
    b = (a+1)%count
    last = (len(rings)-1)*count
    sections = [np.column_stack((np.full(count,len(points)-2),a,b))]
    for offset in range(0,last,count):
        lower = np.column_stack((a,a+count,b+count))
        upper = np.column_stack((a,b+count,b))
        sections.append(np.vstack((lower,upper))+offset)
    sections.append(np.column_stack((np.full(count,len(points)-1),b+last,a+last)))
    start = 0
    for stop,colour,pattern in materials:
        faces = np.vstack(sections[start:stop])
        if reverse:
            faces = faces[:,::-1]
        tri = points[faces]
        normals = c3.nrm(np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0]))
        smooth = np.zeros_like(points)
        for corner in range(3):
            np.add.at(smooth,faces[:,corner],normals)
        ids,local = np.unique(faces.ravel(),return_inverse=True)
        base = len(mesh.P)
        texture = sample if (pattern&255)==c3.PATTERN_ATLAS else {}
        for i in ids:
            mesh.vert(points[i],smooth[i],colour,pat=pattern,bake=pattern!=c3.PATTERN_MIRROR,**texture)
        mesh.T.extend(map(tuple,base+local.reshape(-1,3)))
        start = stop


_PLATE_HALF = (.14, .05)


def _left_target(c3, triangles, eye, centre, fallback):
    """Put the rear flank near the inner edge of the driver's glass."""
    from mirror_optics import reflect_direction
    opaque = triangles['pos'][(triangles['pattern'][:,0]&0x8000)==0].astype(float)
    rear = opaque[(opaque[:,:,0].max(1)>0.) & (opaque[:,:,2].max(1)>eye[2])]
    if not len(rear):
        return None
    # Keep road below the skyline and following cars above it. At the tail
    # the centre ray drops a quarter of the driver's height above the glass.
    tail = rear[:,:,2].max()
    height = centre[1] - .25*(eye[1]-centre[1])
    def blocked(x):
        target = np.array([x,height,tail])
        n = c3.nrm(c3.nrm(eye-centre)+c3.nrm(target-centre))
        inward = c3.frame_from(-n,(0,1,0))[0]
        # Reserve the inner eighth of the central row as a reference. Use the same
        # ray origin offset as the mirror shader and measure the actual opaque shell.
        point = centre+.75*_PLATE_HALF[0]*inward
        t,_ = c3.ray_tris(point+.01*n,reflect_direction(point-eye,n),rear)
        return np.isfinite(t[0])

    inner = centre[0]
    outer = inner+(tail-centre[2])*(fallback[0]-inner)/(fallback[2]-centre[2])
    if not blocked(inner) or blocked(outer):
        return None
    for _ in range(16):
        mid = .5*(inner+outer)
        if blocked(mid):
            inner = mid
        else:
            outer = mid
    return np.array([outer,height,tail])


def _exterior_pod(c3, mesh, side, centre, normal, mount, axis, paint, sample, plate_normal=None):
    # Design C. Dimensions in metres are art direction for this assembly.
    # The long axis of each section points outboard on both sides.
    right,up = c3.frame_from(-normal,(0,1,0))[:2]
    out = -side*right
    width,height = _PLATE_HALF
    a,b = _outline(48,.65)
    def ring(rx,ry,z,dx=0.,dy=0.,taper=0.,bank=0.,sweep=0.):
        return (centre+out*(dx+rx*a)+up*(dy+ry*b*(1.-taper*a)+a*bank)
                +normal*(z+sweep*a))

    # A level glass face, two rubber returns and a narrow rim. The painted
    # crown then tapers into a nose that sweeps towards the car.
    pod = [ring(width+extra,height+extra,z) for extra,z in
           ((0.,0.),(.002,.003),(.009,.005),(.010,.004),(.014,.004),(.018,.001))]
    if plate_normal is not None:
        # Tilt only the glass and its welded rubber return inside the fixed C shell.
        glass_right,glass_up = c3.frame_from(-plate_normal,(0,1,0))[:2]
        pod[0] = centre-side*glass_right*width*a+glass_up*height*b
    pod.extend([
        ring(.161,.071,-.014,-.001, .001,.04,.000,.000),
        ring(.162,.071,-.049,-.005, .003,.10,.001,.012),
        ring(.151,.067,-.090,-.013, .003,.16,.002,.021),
        ring(.127,.059,-.127,-.030, .002,.18,.002,.027),
        ring(.103,.050,-.156,-.043, .000,.16,.001,.024),
        ring(.069,.038,-.182,-.056,-.003,.12,.000,.017),
        ring(.045,.025,-.195,-.065,-.004,.10,.000,.012),
        ring(.022,.012,-.203,-.072,-.005,.05,.000,.006)])
    rubber = (18,21,24)
    finish = c3.PATTERN_ATLAS|c3.PATTERN_SHADE if sample else c3.PATTERN_FLAT
    _loft(c3,mesh,pod,[(1,(205,210,215),c3.PATTERN_MIRROR),
                       (3,rubber,0),(4,(43,46,49),0),(len(pod)+1,paint,finish)],
          reverse=side<0,sample=sample)

    # Embed the mounting gasket in the opaque door panel. The painted
    # support starts inside the gasket and ends inside the housing.
    a,b = _outline(*_GASKET_OUTLINE)
    def ellipse(origin,direction,w,h):
        u,v = c3.frame_from(-direction,(0.,1.,0.))[:2]
        return origin+w*u*a+h*v*b
    gasket = [ellipse(mount+axis*d,axis,_GASKET_HALF[0]*scale,_GASKET_HALF[1]*scale)
              for d,scale in ((-_GASKET_SEAT,.94),(.003,1.),(.009,.98),(.014,.90))]
    _loft(c3,mesh,gasket,[(1,rubber,0),(len(gasket)+1,rubber,0)])
    start = mount+axis*_GASKET_SEAT
    end = centre-.075*out-.105*normal-.036*up
    direction = c3.nrm(end-start)
    support = []
    for f,w,h in ((0.,.047,.024),(.20,.040,.019),(.50,.034,.018),(.75,.041,.023),(1.,.044,.025)):
        origin = start+(end-start)*f-np.array((0.,.012*f*(1.-f),0.))
        support.append(ellipse(origin,c3.nrm(axis*(1.-f)+direction*f),w,h))
    stalk = paint*.94
    _loft(c3,mesh,support,[(1,stalk,finish),(len(support)+1,stalk,finish)],sample=sample)
    if plate_normal is not None:
        normal,right,up = plate_normal,glass_right,glass_up
    return dict(centre=centre.tolist(),normal=normal.tolist(),half_size=[width,height],
                right=right.tolist(),up=up.tolist(),corners=pod[0].tolist())


def build_exterior_mirrors(c3, car, triangles, eye, paint=None):
    from shadow_interior import is_shadow_car
    if not is_shadow_car(car):raise ValueError('Exterior adapter is only for the S1 Shadow')
    eye=np.asarray(eye,float)
    sample=None
    if paint is None:
        paint=exterior_paint(car)
        sample=_side_paint(c3,car,paint)
    paint=np.asarray(paint,float)
    finish=np.full(3,255.) if sample else paint
    mesh=c3.Mesh();reports=[]
    for side in (1,-1):
        centre=np.array((side*1.50,1.03,-1.40))
        target=np.array((side*2.3,.85,6.0))
        normal=c3.nrm(c3.nrm(eye-centre)+c3.nrm(target-centre))
        mount,mount_normal=body_mount(c3,triangles,side,centre[2])
        plate_normal=None
        if side>0:
            aim=_left_target(c3,triangles,eye,centre,target)
            if aim is not None:
                target=aim
                plate_normal=c3.nrm(c3.nrm(eye-centre)+c3.nrm(target-centre))
        report=_exterior_pod(c3,mesh,side,centre,normal,mount,mount_normal,finish,sample,plate_normal)
        report.update(side='left' if side>0 else 'right',driver_side=bool(side*eye[0]>0),
                      rear_target=target.tolist(),mount=mount.tolist(),mount_normal=mount_normal.tolist())
        reports.append(report)
    mesh.PAT=[(p&0x1FFFFFFF)|EXTERIOR_MIRROR for p in mesh.PAT]
    return mesh,dict(exterior=reports,triangles=mesh.tris(),driver_eye=eye.tolist(),paint_colour=paint.tolist())


def build_interior_mirror(c3, car, eye):
    """Thin cabin mirror aimed through the rear window at following traffic."""
    from mirror_optics import select_rear_aperture, fit_aperture, evaluate_aperture, reflect_direction
    eye=np.asarray(eye,float)
    front=car.glass & (car.Nf[:,2]<-.15) & (np.abs(car.Nf[:,0])<.45)
    if not front.any():raise ValueError('No windscreen for the interior mirror mount')
    window=car.T[front].reshape(-1,3)
    header=window[window[:,1]>=window[:,1].max()-.012]
    # The car's centreline lies halfway between the wheel pivots. Mount
    # forward of the header so the offset driver can see the whole glass.
    x=0.0
    z=float(np.median(header[:,2])-.170)
    roof=float(c3.roof_above(car,x,z))
    mount_z=z-.018
    windscreen=float(c3.roof_above(car,x,mount_z))
    if not np.isfinite([roof,windscreen]).all():raise ValueError('Invalid mirror mounting surface')
    # A compact period housing clears the forward sightline under head motion.
    # Allow for the tilt of the housing below the sloping windscreen.
    half_size=(.110,.020)
    centre=np.array((x,roof-half_size[1]-.024,z))
    aperture=select_rear_aperture(car.T,car.glass,car.Nf)
    fitted=fit_aperture(eye,centre,aperture['vertices'],max_half_size=half_size)
    if not fitted['fit']['converged']:raise ValueError('Interior aperture fit did not converge')
    # Pitch the glass about its local horizontal axis. The balanced fit
    # looks above distant traffic. Leave just the lip of the engine cover
    # along the bottom of the reflection at the driver's resting eye.
    dip=np.radians(.95)
    normal=fitted['normal']*np.cos(dip)-fitted['up']*np.sin(dip)
    optics=evaluate_aperture(eye,centre,normal,aperture['vertices'],half_size)
    mesh,report=mirror_assembly(c3,centre,optics['normal'],half_size,(25,26,28),
                               housing_margin=(.010,.006),depth=.012,setback=.015,bezel=.005)
    # The tube cap extends 0.35 radii beyond its ring. Seat it on the
    # inside of the windscreen with a thin adhesive layer under the tip.
    radius=.009
    mount=np.array((x,windscreen-.35*radius-.0003,mount_z))
    # Anchor the short stalk in the back of the case, clear of the glass.
    socket=centre-optics['normal']*.015+optics['up']*.020
    c3.tube(mesh,[mount,socket],[radius,.007],(24,25,27),sides=12)
    ray=reflect_direction(c3.nrm(centre-eye),optics['normal'])
    plane_point=aperture['vertices'][0];plane_normal=aperture['normal']
    distance=float((plane_point-centre)@plane_normal/(ray@plane_normal))
    report.update(mount=mount.tolist(),rear_target=(centre+ray*distance).tolist(),
                  aperture_vertices=aperture['vertices'].tolist(),
                  aperture_area_coverage=optics['metrics']['aperture_area_coverage'],
                  full_aperture_coverage=optics['metrics']['full_coverage'],
                  required_half_size=optics['required_half_size'].tolist(),
                  coverage_scope='optical aperture only; cabin/driver occlusion is checked separately',
                  decision='user selected thin period-compatible housing; do not claim full scene coverage')
    return mesh,report


def mesh_vertices(mesh, dtype):
    """Convert generated geometry, reusing existing paint tiles without editing them."""
    vertices=np.zeros(len(mesh.P),dtype=dtype)
    vertices['pos']=mesh.P
    normal_name='normal' if 'normal' in dtype.names else 'n'
    vertices[normal_name]=mesh.N
    vertices['uv']=mesh.UV
    vertices['tex_base' if 'tex_base' in dtype.names else 'tb']=mesh.TB
    vertices['tex_size' if 'tex_size' in dtype.names else 'ts']=mesh.TS
    light=np.array((0.,.85,-.5));light/=np.linalg.norm(light)
    for i,(colour,pattern) in enumerate(zip(mesh.C,mesh.PAT)):
        rgb=np.asarray(colour,float)
        if pattern&255!=8:
            rgb=rgb*(.72+.28*max(0.,float(np.asarray(mesh.N[i])@light)))
        r,g,b=np.rint(rgb).clip(0,255).astype(int)
        vertices['color'][i]=int(r)|(int(g)<<8)|(int(b)<<16)|0xFF000000
        vertices['pattern'][i]=pattern
    return vertices,np.asarray(mesh.T,dtype='<u4').reshape(-1)
